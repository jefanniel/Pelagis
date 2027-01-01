# Inter Display

`InterDisplay.woff2` is made from `InterVariable.ttf` in
[Inter 4.1](https://github.com/rsms/inter/releases/tag/v4.1), under the SIL Open Font License 1.1
(`LICENSE.txt`). It is the display cut at weights 400 to 600, with Latin characters only, so the
page downloads 33 KB. To rebuild it, with `fonttools` and `brotli` installed:

```bash
python -m fontTools.varLib.instancer InterVariable.ttf opsz=32 wght=400:600 -o display.ttf
python -m fontTools.subset display.ttf --flavor=woff2 --output-file=InterDisplay.woff2 \
  --layout-features=kern,mark,mkmk,ccmp,locl,calt,case,tnum,zero \
  --unicodes="U+0000-017F,U+02C6,U+02DA,U+02DC,U+2000-206F,U+20AC,U+2122,U+2190-2193,U+2212,U+2248,U+2264-2265"
```
