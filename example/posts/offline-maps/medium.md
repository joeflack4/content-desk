# Maps that work without a signal

*Not published yet.*

Hikers lose their signal where they need the map most. So the map has to be on the phone before they leave.

![The strip of map along a route](strip.svg)

## What we tried first

We saved every piece of map that the hiker looked at. It worked at home, and failed on the first real walk: nobody looks at the whole route beforehand.

## What works

Trail Maps now saves a strip of map along the route, two kilometers wide. That takes about 40 MB for a day's walk.

Three things we got wrong on the way:

1. **Too narrow.** With 500 meters, one wrong turn led off the map.
2. **Too detailed.** The closest zoom level took 80% of the space, and nobody missed it.
3. **Too quiet.** People didn't know that the map was saved, so they took screenshots. Now there's a small check mark on the route.

## What it doesn't do

It doesn't know about closed paths. If a bridge is gone since you left home, the saved map still shows it.

[TODO: one sentence about your own first walk with it]

The code that picks the strip: [repo link]

## Before publishing

- [ ] Test the numbers again with the newest version
- [ ] Medium: add the picture of the strip
