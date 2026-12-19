import { PlaneGeometry, ShaderMaterial, Mesh } from 'three'

export function createFire() {
  const geometry = new PlaneGeometry(2, 2)
  const material = new ShaderMaterial({
    uniforms: { time: { value: 0 } },
    vertexShader: `
      varying vec2 point;
      void main(){point=uv;gl_Position=vec4(position.xy,0.,1.);}`,
    fragmentShader: `
      varying vec2 point;
      uniform float time;
      float hash(vec2 p){
        vec3 a=fract(vec3(p.xyx)*.1031);
        a+=dot(a,a.yzx+33.33);
        return fract((a.x+a.y)*a.z);
      }
      float noise(vec2 p){
        vec2 i=floor(p), f=fract(p);
        f=f*f*(3.-2.*f);
        return mix(mix(hash(i),hash(i+vec2(1,0)),f.x),
                   mix(hash(i+vec2(0,1)),hash(i+1.),f.x),f.y);
      }
      void main(){
        vec2 d=min(point,1.-point)*vec2(1.45,1.);
        float edge=min(d.x,d.y);
        if(edge>.19){
          vec2 grid=(point-vec2(.012*sin(time*2.+point.y*15.),time*.08))*vec2(17.,12.);
          float spark=hash(floor(grid));
          float glow=1.-smoothstep(.01,.065,length(fract(grid)-.5));
          float brightness=step(.71,spark)*glow*(.65+.35*sin(time*3.+spark*30.));
          gl_FragColor=vec4(vec3(1.,.38,.09)*brightness,brightness);
          return;
        }
        vec2 q=point*vec2(36.,25.);
        vec2 flow=vec2(0.,time*2.);
        float twist=noise(q*.56-flow*.46);
        q+=vec2(1.7*twist,twist);
        float heat=.56*noise(q-flow)+.28*noise(q*2.1-flow*1.4)+.16*noise(q*4.2-flow*2.);
        float flame=clamp(.53+heat-edge*7.2,0.,1.);
        vec3 fire=mix(vec3(.63,.03,.015),vec3(1.,.24,.015),smoothstep(.24,.64,flame));
        fire=mix(fire,vec3(1.,.89,.34),smoothstep(.7,1.,flame));
        float alpha=smoothstep(.20,.54,flame);
        gl_FragColor=vec4(fire*alpha,alpha);
      }`,
  })
  material.depthWrite = false
  const plane = new Mesh(geometry, material)
  plane.frustumCulled = false
  plane.renderOrder = -1
  return plane
}
