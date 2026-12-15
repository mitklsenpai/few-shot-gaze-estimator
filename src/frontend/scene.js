// Original sample stimulus. Seeded to keep the image identical across sessions.
let seed=873
const rand=()=> (seed=seed*16807%2147483647)/2147483647
const repeat=(n,f)=>Array.from({length:n},(_,i)=>f(i)).join('')
function shore(side,y,width,color,count) {
  return `<g transform="translate(${side?1200:0} ${y}) scale(${side?-1:1} 1)" fill="${color}">
  <path d="M0 0H${width} Q${width*.6} -15 0 -80Z"/>
  ${repeat(count,()=>{const x=rand()*width, factor=1-x/width
    return `<use href="#pine" transform="translate(${x} ${-factor*35}) scale(${.08+factor*(.3+rand()*1.4)})"/>`})}</g>`
}
export default `<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="720" viewBox="0 0 1200 720">
<defs>
<linearGradient id="sky" x2="0" y2="1"><stop stop-color="#739abc"/><stop offset=".53" stop-color="#ffdfbd"/><stop offset="1" stop-color="#feaa79"/></linearGradient>
<linearGradient id="water" x2=".1" y2="1"><stop stop-color="#ffdec1"/><stop offset=".5" stop-color="#78abbc"/><stop offset="1" stop-color="#254966"/></linearGradient>
<path id="pine" d="M0 -116L-9 -81L-4 -84L-15 -61L-9 -65L-21 -40L-12 -44L-25 -17L-17 -20L-30 0H30L17 -20L25 -17L12 -44L21 -40L9 -65L15 -61L4 -84L9 -81Z"/>
</defs>
<rect width="1200" height="720" fill="url(#sky)"/>
<circle cx="812" cy="226" r="100" fill="#ff7447"/>
${repeat(38,()=>`<ellipse cx="${rand()*1200}" cy="${80+rand()*265}" rx="${rand()*180}" ry="${rand()*4}" fill="#fff4db" opacity=".38"/>`)}
<path fill="#9394a8" d="M0 290L190 343L280 299L435 380L770 366L903 318L986 339L1200 230V480H0Z"/>
<path fill="#586f91" d="M60 418Q349 328 487 155L519 151L548 158Q687 326 964 420Z"/>
<path fill="#344e73" d="M509 160L529 157L548 158Q687 326 964 420L654 412L539 209L589 322Z"/>
<path fill="#fff5e8" d="M387 255Q450 201 487 155L519 151L548 158Q583 201 641 254L572 213L589 248L536 191L544 226L512 182L477 235L489 196L430 269L455 219Z"/>
<path fill="#405b7a" d="M0 325L96 314L332 408L592 382L795 404L1040 331L1200 338V478H0Z"/>
<rect y="428" width="1200" height="292" fill="url(#water)"/>
${shore(1,442,462,'#224462',80)}${shore(0,463,460,'#234766',70)}
${repeat(480,()=>`<rect x="${rand()*1200}" y="${434+rand()*290}" width="${rand()*115}" height="${rand()*3}" fill="${rand()>.5?'#fff1da':'#234766'}" opacity=".25"/>`)}
${repeat(90,()=>`<rect x="${700+rand()*170}" y="${434+rand()*260}" width="${rand()*120}" height="2.5" fill="#ffca92" opacity=".68"/>`)}
${shore(0,535,315,'#112e47',52)}${shore(1,580,215,'#102e45',40)}
<g transform="translate(800 520)">
<path fill="#943631" d="M-76 0L-63 -181H-46L-57 0ZM76 0L63 -181H46L57 0Z"/>
<path fill="#e44c26" d="M-76 0L-63 -181H-54L-66 0ZM66 0L54 -181H63L76 0ZM-92 -148H92V-135H-92ZM-104 -188Q0 -175 104 -188L99 -167Q0 -157 -99 -167Z"/>
<path fill="#1a2b41" d="M-119 -201Q0 -182 119 -201L109 -187Q0 -171 -109 -187ZM-82 0V-38H-53V0ZM82 0V-38H53V0ZM-10 -168H10V-145H-10Z"/>
${repeat(24,i=>`<path d="M${rand()*20-86} ${i*4}h18m116 0h18" stroke="#8d4231" stroke-width="3" opacity="${.6-i*.025}"/>`)}</g>
<path d="M0 612L140 653L316 672L425 720H0ZM1200 610L1080 662L943 692L897 720H1200Z" fill="#10283c"/>
${repeat(8,()=>`<path transform="translate(${205+rand()*143} ${110+rand()*78}) scale(${.4+rand()})" d="M-16 -6Q-3 -4 0 3Q6 -6 16 -5" stroke="#253e58" stroke-width="2" fill="none"/>`)}
</svg>`
