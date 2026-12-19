export function gallery(image) {
  const slides = [
    { src: '/fuji.png', name: 'Hoàng hôn bên hồ' },
    { src: '/anime.png', name: 'Cô gái áo đỏ' },
    { src: '/tet-9.jpg', name: 'Mâm cơm Tết' },
  ]
  let index = 0
  let transition
  const reduced = matchMedia('(prefers-reduced-motion: reduce)')
  for (const { src } of slides.slice(1)) {
    const preload = new Image()
    preload.src = src
  }
  function select(next, dir) {
    transition?.()
    const old = image.cloneNode()
    old.removeAttribute('id')
    old.alt = ''
    index = next
    const slide = slides[index]
    image.src = slide.src
    image.alt = slide.name
    if (image.hidden || reduced.matches) return
    image.before(old)
    const timing = { duration: 320, easing: 'cubic-bezier(.22,.65,.32,1)' }
    const outgoing = old.animate(
      [
        { transform: 'translateX(0)' },
        { transform: 'translateX(' + -100 * dir + '%)' },
      ],
      timing,
    )
    const incoming = image.animate(
      [
        { transform: 'translateX(' + 100 * dir + '%)' },
        { transform: 'translateX(0)' },
      ],
      timing,
    )
    transition = () => {
      outgoing.cancel()
      incoming.cancel()
      old.remove()
      transition = null
    }
    outgoing.onfinish = () => {
      old.remove()
      if (incoming.playState === 'finished') transition = null
    }
  }
  return {
    current: () => slides[index],
    move(dir) {
      select((index + dir + slides.length) % slides.length, dir)
    },
    upload(src, name) {
      slides[3] = { src, name }
      select(3, 1)
    },
    stop() {
      transition?.()
    },
  }
}
