// WebGL2 adaptation of Febucci's 2D Fire (CC0), with procedural noise
// from Improved Fireball by richmr2174 and Ahaugas (CC0).
// https://godotshaders.com/shader/2d-fire/
// https://godotshaders.com/shader/improved-risingFire/
import {ShaderMount,getShaderColorFromString} from '@paper-design/shaders'

const risingFire=`#version 300 es
precision highp float;
uniform mediump float u_time;
uniform mediump vec2 u_resolution;
uniform vec4 u_fire;
uniform vec4 u_medal;
uniform vec4 u_spark;
out vec4 fragColor;

float snoise(vec3 uv, float res)
{
    const vec3 s = vec3(1e0, 1e2, 1e3);
    uv *= res;

    vec3 uv0 = floor(mod(uv, res)) * s;
    vec3 uv1 = floor(mod(uv + vec3(1.0), res)) * s;

    vec3 f = fract(uv);
    f = f * f * (3.0 - 2.0 * f);

    vec4 v = vec4(uv0.x + uv0.y + uv0.z, uv1.x + uv0.y + uv0.z,
                  uv0.x + uv1.y + uv0.z, uv1.x + uv1.y + uv0.z);

    vec4 r = fract(sin(v * 1e-1) * 1e3);
    float r0 = mix(mix(r.x, r.y, f.x), mix(r.z, r.w, f.x), f.y);

    r = fract(sin((v + uv1.z - uv0.z) * 1e-1) * 1e3);
    float r1 = mix(mix(r.x, r.y, f.x), mix(r.z, r.w, f.x), f.y);

    return mix(r0, r1, f.z) * 2.0 - 1.0;
}

void main() {
    vec2 uv = gl_FragCoord.xy / u_resolution;
    float x = uv.x - 0.5;
    float y = uv.y - 0.30;
    // WebGL's Y axis points up. Scroll the noise upwards, with slower
    // sideways turbulence so individual tongues stretch above the avatar.
    float t = u_time;
    vec3 flow = vec3(x, y * 0.47 - t * 0.38, t * 0.065);
    float sway = snoise(flow, 4.0);
    flow.x += (0.035 + 0.08 * max(y, 0.0)) * sway;
    float noise = 0.5 + 0.43 * snoise(flow, 10.0)
                      + 0.15 * snoise(flow, 21.0)
                      + 0.07 * snoise(flow, 42.0);
    // 2D Fire height gradient and spread, wrapped around the avatar base.
    float spread = abs(x) + 0.25 * max(y, 0.0);
    float surge = 0.09 * sin(t * 4.1) + 0.05 * sway;
    float gradient = 1.10 - (1.24 - surge) * max(y, 0.0)
                     - 0.8 * smoothstep(0.20, 0.45, spread);
    float base = length(vec2(x, min(y, 0.0) * 1.25));
    float heat = gradient - noise;
    float edge = smoothstep(0.0, 0.075, heat);
    vec3 rgb = mix(u_fire.rgb, u_medal.rgb, smoothstep(0.12, 0.24, heat));
    rgb = mix(rgb, u_spark.rgb, smoothstep(0.34, 0.54, heat));
    float alpha = edge * (1.0 - smoothstep(0.31, 0.40, base))
                       * (1.0 - smoothstep(0.89, 1.0, uv.y));
    fragColor = vec4(rgb * alpha, alpha);
}`

const speed=1.2

export function mountFire(host,index){
  if(!host.isConnected)return
  const style=getComputedStyle(host)
  const color=key=>getShaderColorFromString(style.getPropertyValue(key).trim())
  const button=document.getElementById('toggleFire')
  const rate=()=>button.getAttribute('aria-pressed')==='true'?speed:0
  const shader=new ShaderMount(host,risingFire,{
    u_fire:color('--fire'),u_medal:color('--medal'),u_spark:color('--spark')
  },undefined,rate(),index*3650,1.5,65536)
  const motion=()=>shader.setSpeed(rate())
  const fallback=()=>{
    dispose()
    host.classList.add('spriteFire')
  }
  const canvas=host.querySelector('canvas')
  const dispose=()=>{
    canvas.removeEventListener('webglcontextlost',fallback)
    button.removeEventListener('firechange',motion)
    shader.dispose()
  }
  canvas.addEventListener('webglcontextlost',fallback)
  button.addEventListener('firechange',motion)
  return dispose
}
