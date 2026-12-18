import { Resvg } from '@resvg/resvg-js'
import pngToIco from 'png-to-ico'
import fs from 'node:fs'
const cols = [
  '#12c2fa',
  '#277dff',
  '#6957f5',
  '#b747e8',
  '#ed326c',
  '#ff633b',
  '#ffae11',
  '#ffda15',
  '#96dc29',
  '#12d88b',
  '#08caca',
  '#12c2fa',
]
const ribbons = cols
  .slice(0, -1)
  .map(
    (c, i) =>
      `<g transform="rotate(${(i * 360) / 11} 128 128)"><rect x="113" y="23" width="30" height="66" rx="15" transform="rotate(-32 128 57)" fill="url(#t${i})" opacity=".96"/></g>`
  )
  .join('')
const defs = cols
  .slice(0, -1)
  .map(
    (c, i) =>
      `<linearGradient id="t${i}" x2=".55" y2="1"><stop stop-color="${c}"/><stop offset="1" stop-color="${cols[i + 1]}"/></linearGradient>`
  )
  .join('')
const img = `<svg xmlns="http://www.w3.org/2000/svg" width="256" height="256" viewBox="0 0 256 256">
 <defs>${defs}<linearGradient id="k" x1="0" y1="0" x2=".4" y2="1"><stop stop-color="#262730"/><stop offset="1" stop-color="#0a0b0e"/></linearGradient></defs>
 <rect x="4" y="4" width="248" height="248" rx="59" fill="url(#k)" stroke="#35353c" stroke-width="3"/>
 ${ribbons}
 <circle cx="128" cy="128" r="30" fill="none" stroke="#f8f8ff" stroke-width="9"/>
 <circle cx="128" cy="128" r="12" fill="#f8f8ff"/>
</svg>`
fs.writeFileSync('ui/pictures/mark.png', new Resvg(img).render().asPng())
fs.writeFileSync('app.ico', await pngToIco('ui/pictures/mark.png'))
