// Called against the unmodified, pinned Export Viewer in a fresh page.
async ({s, modelName, hdrName, motion, parts = {}, aim = null}) => {
  const v = window.viewer, T = v.THREE, m = v.models[0], V = T.Vector3;
  if (v.models.length !== 1 || !v.env.equirect || v.env.name !== v.CONFIG.defaultHDR)
    throw Error('Expected one model and the requested HDR. Refusing fallback lighting.');
  // Send keys from the page body, like a real key press. The viewer checks where a key came from.
  const key = key => document.body.dispatchEvent(new KeyboardEvent('keydown',{key,bubbles:true}));
  const next = () => new Promise(resolve => requestAnimationFrame(resolve));
  v.physics.autoDrop = v.physics.enabled = false;
  v.select(m);
  v.resetToOrigin();
  v.deselect();
  if (!m.held || m.body) throw Error('Unable to hold placement');
  if (m.mixer) {key(' '); m.mixer.setTime(0);}
  m.name = m.root.name = modelName;
  v.env.name = hdrName;
  const rad = T.MathUtils.degToRad;
  const root = m.root;
  root.rotation.set(...s.rotation.map(rad), 'YXZ');
  root.position.set(0,0,0);
  root.updateMatrixWorld(true);
  const meshes = [], materialNames = new Set();
  let vertices=0;
  root.traverseVisible(o => {
    if (!o.isMesh || !o.geometry.attributes.position) return;
    meshes.push(o);
    if (o.isSkinnedMesh) o.skeleton.update();
    vertices += o.geometry.attributes.position.count * (o.isInstancedMesh ? o.count : 1);
    for (const mat of [].concat(o.material)) if (mat?.name) materialNames.add(mat.name);
  });
  if (!vertices) throw Error('Model has no visible mesh vertices');
  // glTF loaders rename nodes, so compare the names stored in the file.
  const fileName = o => {while (o && !o.userData.name) o = o.parent; return o?.userData.name;};
  const pick = names => meshes.filter(o => names.includes(fileName(o)));
  const subject = parts.subject?.length ? pick(parts.subject) : meshes;
  if (!subject.length) throw Error('The framing subject is not visible');
  // Measure the surface itself, including instancing and the chosen animation pose.
  // An animation passes [time, turn] samples, so it is grounded and framed as a whole.
  const point = new V(), matrix = new T.Matrix4(), instance = new T.Matrix4();
  function walk(fn, only = meshes) {
    for (const [time, turn] of motion?.fit ?? [[0,0]]) {
      if (motion && m.mixer) {
        m.mixer.setTime(time);
        root.updateMatrixWorld(true);
      }
      for (const o of only) {
        if (motion && o.isSkinnedMesh) o.skeleton.update();
        const n = o.isInstancedMesh ? o.count : 1;
        for (let i=0;i<n;i++) {
          if (o.isInstancedMesh) {
            o.getMatrixAt(i,instance);
            matrix.multiplyMatrices(o.matrixWorld,instance);
          } else matrix.copy(o.matrixWorld);
          for (let j=0;j<o.geometry.attributes.position.count;j++) {
            o.getVertexPosition(j,point);
            fn(point.applyMatrix4(matrix),turn);
          }
        }
      }
    }
    if (motion && m.mixer) m.mixer.setTime(0);
  }
  const sun = v.scene.children.find(c=>c.isDirectionalLight);
  const center = new V(), projected = new T.Box3();
  let clipped = false, eye = null;
  if (s.camera) {
    // Let the viewer look through the camera itself, so its ground and path tracer follow along.
    const same = text => String(text ?? '').replaceAll('_',' ').trim().toLowerCase() === s.camera.replaceAll('_',' ').trim().toLowerCase();
    if (!m.cameras) throw Error('This earlier viewer build cannot open cameras inside a GLB. Prepare the current one');
    const found = m.cameras.filter(c => same(c.userData.name) || same(c.name));
    if (found.length !== 1) throw Error(`Found ${found.length} cameras named ${s.camera}`);
    eye = found[0];
    const row = [...document.querySelectorAll('#sceneTree .label')].find(e => e.textContent === (eye.userData.name || eye.name));
    if (!row) throw Error('This viewer build cannot open cameras inside a GLB');
    v.resetToOrigin();
    row.click();
    new T.Box3().setFromObject(root).getCenter(center);
  } else {
    const box = new T.Box3();
    walk(p => box.expandByPoint(p));
    box.getCenter(center);
    if (!(box.getSize(new V()).length()>0) || !Number.isFinite(center.y))
      throw Error('Invalid or empty bounds');
    root.position.set(-center.x,-box.min.y,-center.z);
    m.freeHeight = true;
    root.updateMatrixWorld(true);
    v.setPartVisible(m.inner,true); // Refresh the viewer's shadow frame after the pose change.
    center.add(root.position);
    const aimed = new T.Box3();
    if (subject.length < meshes.length) walk(p => aimed.expandByPoint(p),subject);
    const target = (aimed.isEmpty() ? center : aimed.getCenter(new V())).clone().add(new V(...s.offset));
    const a = rad(s.azimuth), e = rad(s.elevation);
    const z = new V(Math.sin(a)*Math.cos(e),Math.sin(e),Math.cos(a)*Math.cos(e));
    const x = new V(Math.cos(a),0,-Math.sin(a)), y = new V().crossVectors(z,x);
    const tan = Math.tan(rad(s.fov)/2), aspect = v.camera.aspect, up = new V(0,1,0);
    // Where the first camera would see a point later in a turntable or orbit.
    const seen = (p,turn) => !turn ? p : motion.kind==='orbit' ?
      p.sub(target).applyAxisAngle(up,-turn).add(target) : p.applyAxisAngle(up,turn);
    // Distance that fits the subject, and how far its outline sits off center at that distance.
    function fit() {
      let dist = 0;
      walk((p,turn) => {
        seen(p,turn);
        p.sub(target);
        dist = Math.max(dist,p.dot(z) + Math.max(Math.abs(p.dot(x))/aspect,Math.abs(p.dot(y)))/(s.fill*tan));
      },subject);
      return s.distance ?? dist;
    }
    let dist = fit();
    // Perspective shifts an outline off the center of its box. Slide the camera until it is centered.
    for (let i=0;i<(s.framing?.center ? 6 : 0);i++) {
      const r = [Infinity,-Infinity,Infinity,-Infinity];
      walk((p,turn) => {
        seen(p,turn);
        p.sub(target);
        const depth = dist-p.dot(z), h = p.dot(x)/depth, u = p.dot(y)/depth;
        r[0] = Math.min(r[0],h); r[1] = Math.max(r[1],h); r[2] = Math.min(r[2],u); r[3] = Math.max(r[3],u);
      },subject);
      target.addScaledVector(x,(r[0]+r[1])/2*dist).addScaledVector(y,(r[2]+r[3])/2*dist);
      dist = fit();
    }
    if (!(dist > 0)) throw Error('Invalid camera distance');
    const pose = {name:'Product', position:target.clone().addScaledVector(z,dist).toArray(),
        target:target.toArray(),fov:s.fov,near:Math.min(.005,dist/100),far:Math.max(100,dist*10)};
    v.applyCamera(pose);
    v.camera.updateMatrixWorld(true);
    walk((p,turn) => projected.expandByPoint(seen(p,turn).project(v.camera)),subject);
    clipped = [...projected.min.toArray(),...projected.max.toArray()].some(n=>!Number.isFinite(n)||Math.abs(n)>1.0001);
    if (clipped && s.distance === null) throw Error('Automatic camera clipped the subject');
  }
  sun.intensity *= s.key;
  v.scene.environmentIntensity = s.environment;
  for (const desc of s.lights) {
    const {light,proxy} = v.addLight(desc.type);
    light.position.copy(center).add(new V(...desc.position));
    light.lookAt(center);
    light.color.set(desc.color);
    light.intensity = desc.intensity;
    if (desc.type==='area') [light.width,light.height] = desc.size;
    proxy.visible = false;
    light.updateMatrixWorld(true);
  }
  v.deselect();
  if (s.glass==='strict') {
    if (!m.glass.length) throw Error('No eligible KeyShot volume glass in this GLB');
    v.toggleGlassReading();
    if (v.glassReading.openPBR) throw Error('Glass mode did not change');
  }
  for (let i=0;i<({aces:0,agx:2,neutral:3})[s.tone];i++) key('t');
  v.renderer.toneMappingExposure = s.exposure;
  v.setBackgroundColor(s.background,{save:false,quiet:true});
  Object.assign(v.ground,{enabled:s.ground!=='off',litFloor:s.ground==='lit',only:s.ground==='only',
    reflections:s.reflection>0,strength:s.reflection,roughness:s.roughness,
    reflectEnvironment:s.reflectHDR,cast:s.shadow,occlusion:s.ao});
  v.applyGround();
  v.hdri.rotation = s.hdriRotation;
  v.applyHDRI(s.showHDR);
  // ----- Film settings. All are off unless the shot asks for them -----
  const scale = m.inner.scale.x;   // viewer units per meter of the file
  if (s.bloom) v.setBloom({enabled:true,...s.bloom},{save:false});
  if (s.fog) {
    const color = new T.Color();
    Array.isArray(s.fog.color) ? color.setRGB(...s.fog.color) : color.set(s.fog.color);
    v.scene.fog = new T.FogExp2(color,s.fog.density/scale);
  }
  if (eye) {
    for (const o of meshes) for (const mat of [].concat(o.material)) for (const slot of ['map','normalMap'])
      if (mat[slot]) {mat[slot].anisotropy = 8; mat[slot].needsUpdate = true;}   // ground seen at a shallow angle
    // The renderer draws materials in the order they finished loading, which can vary from run to
    // run. Where two surfaces share a depth, that order decides which one shows. Keep the usual
    // order, smallest textures first, every time.
    const pixels = mat => Object.values(mat).reduce((n,x) => n+(x?.isTexture && x.image ? x.image.width*x.image.height : 0),0);
    const materials = [...new Set(meshes.flatMap(o => o.material))].map((mat,i) => [pixels(mat),i,mat]);
    const rank = new Map([...materials.sort((a,b) => a[0]-b[0] || a[1]-b[1]).map(m => m[2]),...meshes].map((item,i) => [item,i]));
    const place = item => rank.get(item) ?? 1e6+item.id;
    const first = (a,b) => a.groupOrder-b.groupOrder || a.renderOrder-b.renderOrder;
    v.renderer.setOpaqueSort((a,b) => first(a,b) || place(a.material)-place(b.material) || a.z-b.z || place(a.object)-place(b.object));
    v.renderer.setTransparentSort((a,b) => first(a,b) || b.z-a.z || place(a.object)-place(b.object));
  }
  if (s.sun) {
    if (s.sun.color) sun.color.set(s.sun.color);
    sun.intensity = s.sun.intensity ?? sun.intensity;
    sun.castShadow = true;
    if (s.sun.map) {
      sun.shadow.mapSize.setScalar(s.sun.map);
      sun.shadow.map?.dispose();
      sun.shadow.map = null;
    }
    // Flames and lamps give light. They should not throw a shadow.
    const glows = mat => mat.emissive && mat.emissiveIntensity*Math.max(mat.emissive.r,mat.emissive.g,mat.emissive.b) > 1;
    for (const o of meshes) if ([].concat(o.material).some(glows)) o.castShadow = false;
    // An open sheet such as terrain has no back faces to stop light leaking through.
    for (const o of pick(parts.sheets ?? [])) for (const mat of [].concat(o.material)) {mat.shadowSide = T.DoubleSide; mat.needsUpdate = true;}
  }
  const size = new V(), ahead = new V(), pivot = new V(), toSun = new V(...(s.sun?.direction ?? [0,1,0])).normalize();
  const keyWay = sun.position.clone().sub(sun.target.position).normalize();
  // A camera ride over open ground needs nothing from the viewer's own loop.
  const ride = eye && !s.samples && !v.ground.enabled, glow = v.bloom?.enabled;
  window.shotAim = aim;
  // Pose the camera and sun for one draw.
  if (eye && !s.samples || s.sun) window.aim = () => {
    root.updateMatrixWorld(true);
    const cam = v.camera;
    if (eye) {
      eye.matrixWorld.decompose(cam.position,cam.quaternion,size);
      const [pitch,yaw] = window.shotAim?.turn ?? [0,0];
      if (pitch || yaw) cam.quaternion.multiply(new T.Quaternion().setFromEuler(new T.Euler(rad(pitch),rad(yaw),0,'YXZ')));
      cam.fov = window.shotAim?.fov ?? eye.fov;
      const [near,far] = s.clip ?? [eye.near,eye.far];
      cam.near = near*scale;
      cam.far = far*scale;
      cam.updateProjectionMatrix();
      cam.updateMatrixWorld(true);
    }
    const box = sun.shadow.camera;
    if (ride && !s.sun?.reach) {
      // The viewer's own rule for its shadow area, applied to this pose. Its loop would apply it
      // every 20th screen refresh, so the same frame could get different shadows.
      const all = new T.Box3().setFromObject(root), reach = Math.max(all.getSize(size).length()/2,all.max.y)*1.2+.05;
      all.getCenter(sun.target.position);
      sun.position.copy(sun.target.position).addScaledVector(keyWay,reach*2);
      box.left = box.bottom = -reach;
      box.right = box.top = reach;
      box.near = .01;
      box.far = reach*4;
      box.updateProjectionMatrix();
      sun.shadow.normalBias = reach*2/sun.shadow.mapSize.x*1.5;
      sun.shadow.bias = -.0002;
    }
    if (s.sun?.reach) {
      // The sharp part of the shadow map travels with the camera, mostly ahead of it.
      const reach = s.sun.reach*scale, depth = (s.sun.depth ?? s.sun.reach*6)*scale;
      pivot.copy(cam.position).addScaledVector(ahead.set(0,0,-1).applyQuaternion(cam.quaternion),reach*.72);
      sun.position.copy(pivot).addScaledVector(toSun,depth/2);
      box.left = box.bottom = -reach;
      box.right = box.top = reach;
      box.near = depth/360;
      box.far = depth;
      box.updateProjectionMatrix();
      sun.shadow.normalBias = 2*reach/sun.shadow.mapSize.x*2.2;
      sun.shadow.bias = -.0009;
      sun.target.position.copy(pivot);
    } else if (s.sun) {
      // Keep the viewer's own shadow frame around the product and only move the light.
      pivot.copy(sun.target.position);
      const away = sun.position.distanceTo(pivot);   // measure before the position is overwritten
      sun.position.copy(pivot).addScaledVector(toSun,away);
    }
    sun.updateMatrixWorld(true);
    sun.target.updateMatrixWorld(true);
  };
  // Hide the scene between captures, or every frame of a ride would be drawn twice.
  if (ride) {
    const draw = window.aim;
    window.aim = () => {v.scene.visible = true; if (glow) v.bloom.enabled = true; draw();};
    window.rest = () => {v.scene.visible = false; if (glow) v.bloom.enabled = false;};
  }
  if (s.framing) {
    // Draw the subject alone, in white, through a lens twice as wide as the shot. This measures
    // real pixels: margins even where a part leaves the frame, and the exposure of the subject.
    const layer = 7, wide = Math.min(1024,s.size[0]*2), W = wide, H = Math.round(wide*s.size[1]/s.size[0]);
    for (const o of subject) o.layers.enable(layer);
    const plate = new T.WebGLRenderTarget(W,H);
    // Paint parts in one flat color, but keep which sides of a surface show. A face that the picture
    // leaves out, because it points away, must not count as visible or hide anything.
    const paint = color => {
      const sides = [T.FrontSide,T.BackSide,T.DoubleSide].map(side => [side,new T.MeshBasicMaterial({color,side,fog:false})]);
      return new Map(sides);
    };
    const white = paint(0xffffff), black = paint(0), unseen = new T.MeshBasicMaterial({visible:false});
    const pixels = new Uint8Array(W*H*4), copy = new OffscreenCanvas(W/2,Math.round(H/2)), ctx = copy.getContext('2d',{willReadFrequently:true});
    // What can hide the subject: every solid mesh that is not part of it. Glass, flames and cutouts do not count.
    const solid = mat => mat && mat.visible && !mat.transparent && !(mat.transmission > 0) && !(mat.alphaTest > 0);
    const apart = new Set([...subject,...pick(parts.left_out ?? [])]), shield = layer-1;
    const shields = s.framing.occlusion ? meshes.filter(o => !apart.has(o) && [].concat(o.material).some(solid)) : [];
    for (const o of shields) o.layers.enable(shield);
    const dress = (parts,coat,counts) => {
      for (const o of parts) {
        const wear = mat => counts(mat) ? coat.get(mat.side) : unseen;
        o.material = Array.isArray(o.material) ? o.material.map(wear) : wear(o.material);
      }
    };
    const open = new Uint8Array(s.framing.occlusion ? W*H*4 : 0);
    window.measure = () => {
      const r = v.renderer, cam = v.camera.clone(), clear = new T.Color(), {background,overrideMaterial,visible} = v.scene;
      const worn = [...subject,...shields].map(o => [o,o.material]);
      for (const i of [0,5,8,9]) cam.projectionMatrix.elements[i] /= 2;
      cam.projectionMatrixInverse.copy(cam.projectionMatrix).invert();
      cam.layers.set(layer);
      r.getClearColor(clear);
      const alpha = r.getClearAlpha(), target = r.getRenderTarget(), auto = r.autoClear;
      try {
        Object.assign(v.scene,{background:null,overrideMaterial:null,visible:true});
        dress(subject,white,mat => mat?.visible);
        dress(shields,black,solid);
        r.setClearColor(0x000000,1);
        r.setRenderTarget(plate);
        r.clear();
        r.render(v.scene,cam);
        r.readRenderTargetPixels(plate,0,0,W,H,pixels);
        if (open.length) {
          // Once more, behind everything solid. What stays white can really be seen.
          r.clear();
          r.autoClear = false;
          cam.layers.set(shield);
          r.render(v.scene,cam);
          cam.layers.set(layer);
          r.render(v.scene,cam);
          r.readRenderTargetPixels(plate,0,0,W,H,open);
        }
      } finally {
        for (const [o,material] of worn) o.material = material;
        r.autoClear = auto;
        Object.assign(v.scene,{background,overrideMaterial,visible});
        r.setRenderTarget(target);
        r.setClearColor(clear,alpha);
      }
      let x0 = W, x1 = -1, y0 = H, y1 = -1;
      for (let j=0,i=0;j<H;j++) for (let k=0;k<W;k++,i+=4) if (pixels[i] > 127) {
        x0 = Math.min(x0,k); x1 = Math.max(x1,k); y0 = Math.min(y0,j); y1 = Math.max(y1,j);
      }
      if (x1 < 0) return {margins:null, area:0};
      // The shot is the middle half of the plate. Left, right, top, bottom, as shares of the frame.
      const edge = n => Math.round(n*1e4)/1e4;
      const margins = [x0/W*2-.5, 1.5-(x1+1)/W*2, 1.5-(y1+1)/H*2, y0/H*2-.5].map(edge);
      ctx.drawImage(r.domElement,0,0,copy.width,copy.height);
      const shot = ctx.getImageData(0,0,copy.width,copy.height).data;
      let count = 0, blown = 0, dark = 0, sum = 0, inside = 0, hidden = 0;
      for (let j=0;j<copy.height;j++) for (let k=0;k<copy.width;k++) {
        const mask = ((H-1-Math.floor(H/4)-j)*W+k+Math.floor(W/4))*4;
        if (!(pixels[mask] > 127)) continue;
        const i = (j*copy.width+k)*4, low = Math.min(shot[i],shot[i+1],shot[i+2]), high = Math.max(shot[i],shot[i+1],shot[i+2]);
        count++;
        // Tone mapping approaches white without reaching it. Two channels this high show no surface.
        if (shot[i]+shot[i+1]+shot[i+2]-low-high >= 249) blown++;
        if (high <= 2) dark++;
        sum += .2126*shot[i]+.7152*shot[i+1]+.0722*shot[i+2];
      }
      for (let j=H/4|0;open.length && j<H-(H/4|0);j++) for (let k=W/4|0;k<W-(W/4|0);k++) {
        const i = (j*W+k)*4;
        if (pixels[i] > 127) {inside++; hidden += open[i] <= 127;}
      }
      const share = n => count ? edge(n/count) : 0;
      return {margins, area:edge(count/(copy.width*copy.height)), blown:share(blown), black:share(dark), mean:share(sum/255),
              ...(inside ? {occluded:edge(hidden/inside)} : {})};
    };
  }
  if (!ride) {await next(); await next();}
  if (s.samples) {
    await v.togglePathTracing();
    if (!v.pt.enabled || !v.pt.tracer) throw Error('Path tracing unavailable');
    // Eliminate the viewer transition from raster to the sampled buffer.
    v.pt.tracer.fadeDuration = 0;
  }
  const gl = v.renderer.getContext(), info = gl.getExtension('WEBGL_debug_renderer_info');
  return {gpu:gl.getParameter(info ? info.UNMASKED_RENDERER_WEBGL : gl.RENDERER), meshes:meshes.length, vertices, materials:[...materialNames].slice(0,100),
    glassMaterials:m.glass.length, rootPosition:root.position.toArray(),
    rootQuaternion:root.quaternion.toArray(), importYaw:v.CONFIG.modelYaw*180/Math.PI,
    projectedBounds:eye ? null : [projected.min.toArray(),projected.max.toArray()],clipped,
    hdrPixels:[v.env.equirect.image.width,v.env.equirect.image.height],
    engine:'Export Viewer',threeRevision:T.REVISION};
}
