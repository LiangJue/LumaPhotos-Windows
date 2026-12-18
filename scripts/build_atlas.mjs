// Optional data build, never run by the app. See scripts/build_atlas.py.
import fs from 'node:fs'
import path from 'node:path'
import { pathToFileURL } from 'node:url'
import { createRequire } from 'node:module'
import { gunzipSync } from 'node:zlib'
const dir = path.resolve(process.argv[2])
const req = createRequire(path.join(dir, 'buildtools', 'package.json'))
const { default: tile } = await import(pathToFileURL(req.resolve('geojson-vt')).href)
const layers = [
  ['land', 0],
  ['urban_areas', 4],
  ['lakes', 0],
  ['rivers_lake_centerlines', 2],
  ['admin_1_states_provinces_lines', 3],
  ['admin_0_boundary_lines_land', 0],
  ['roads', 4],
]
for (const [name, base] of layers) {
  const file = path.join(dir, name)
  const data = JSON.parse(gunzipSync(fs.readFileSync(file + '.json.gz')))
  const index = tile(data, {
    maxZoom: 9,
    extent: 16384,
    tolerance: 11,
    buffer: 48,
    indexMaxZoom: 3,
    indexMaxPoints: 80000,
  })
  const out = fs.openSync(file + '.parts', 'w')
  let n = 0
  for (let z = base; z <= 7; z++) {
    for (let x = 0; x < 2 ** z; x++)
      for (let y = 0; y < 2 ** z; y++) {
        const current = index.getTile(z, x, y)
        if (!current) continue
        const contents = []
        for (const f of current.features) {
          if (f.tags.z > z) continue
          const lines = f.geometry.map((line) => line.flat()).filter((l) => l.length >= 4)
          if (lines.length) contents.push([f.tags.k, lines])
        }
        if (contents.length) {
          fs.writeSync(out, JSON.stringify([z, x, y, contents]) + '\n')
          n++
        }
      }
  }
  fs.closeSync(out)
  console.log(name, n, 'tiles')
  if (global.gc) global.gc()
}
