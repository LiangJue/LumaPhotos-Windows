import { useState, useMemo, useEffect } from 'react'
import { Modal } from '../common'
import type { Info, Item } from '../model'
import type { Point, Lens } from '../places'
import { AtlasMap, type ZoomTo } from './AtlasMap'
import { gazetteer, type Names } from './tiles'

export default function PhotoMap({
  item,
  location,
  close,
}: {
  item: Item
  location: NonNullable<Info['location']>
  close: () => void
}) {
  const [names, set] = useState<Names>()
  const [target, zoom] = useState<ZoomTo>()
  const [lens] = useState<Lens>({})
  const photos = useMemo(() => new Map([[item.id, item]]), [item])
  const points = useMemo<Point[]>(
    () => [
      {
        id: item.id,
        via: location.via,
        time: location.capturedAt,
        lat: location.latitude,
        lon: location.longitude,
        place: location.place || '',
        district: location.district,
        city: location.city ?? null,
        country: location.country || '',
      },
    ],
    [item, location]
  )
  useEffect(() => {
    let live = true
    gazetteer()
      .then((value) => {
        if (live) set(value)
      })
      .catch(() => {})
    return () => {
      live = false
    }
  }, [])
  return (
    <Modal className="photo-map" caption="拍摄位置" close={close}>
      <p>{[location.place, location.district, item.name].filter(Boolean).join(' · ')}</p>
      <AtlasMap
        points={points}
        photos={photos}
        names={names}
        lens={lens}
        target={target}
        selected={new Set()}
        reset={() => {}}
        visible={() => {}}
        choose={() => zoom({ points, max: 14 })}
      />
      <div className="photo-map-foot">
        <span>
          {location.latitude.toFixed(5)}, {location.longitude.toFixed(5)}
        </span>
        <small>仅查看这一项，不会建立图库索引</small>
      </div>
    </Modal>
  )
}
