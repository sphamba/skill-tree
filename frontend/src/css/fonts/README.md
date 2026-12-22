# Fonts

The app serves these fonts, so that it looks the same on each computer. See [ADR 0015](../../../../docs/adr/0015-frontend-style.md).

| Files                       | Font                                   | Source                                                                         | License                                                                                                        |
| --------------------------- | -------------------------------------- | ------------------------------------------------------------------------------ | -------------------------------------------------------------------------------------------------------------- |
| `tex-gyre-adventor-*.woff2` | TeX Gyre Adventor 2.609, by GUST       | [GUST e-foundry](https://www.gust.org.pl/projects/e-foundry/tex-gyre/adventor) | [GUST Font License](tex-gyre-adventor-GUST-FONT-LICENSE.txt), which is the [LPPL 1.3c](LPPL-1.3c.txt) or later |
| `noto-sans*.woff2`          | Noto Sans, by the Noto Project Authors | [google/fonts](https://github.com/google/fonts/tree/main/ofl/notosans)         | [SIL Open Font License 1.1](noto-sans-OFL.txt)                                                                 |

The files are not the original files:

- TeX Gyre Adventor has only a different format (WOFF2 and not OTF). The original files are at the source.
- Noto Sans has only the weights 400 to 700, the normal width, and the Latin and Greek letters with punctuation and symbols:

```sh
fonttools varLib.instancer NotoSans.ttf wdth=100 wght=400:700 -o small.ttf
pyftsubset small.ttf --layout-features='*' --flavor=woff2 --output-file=noto-sans.woff2 \
  --unicodes='U+0000-024F,U+0259,U+02B0-03FF,U+1E00-1EFF,U+2000-20CF,U+2100-218F,U+2190-22FF,U+25A0-25FF,U+2C60-2C7F,U+A720-A7FF,U+FB00-FB04,U+FFFD'
```
