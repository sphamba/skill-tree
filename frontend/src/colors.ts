/** The angle between the hues of two themes. No two themes have the same hue. */
const GOLDEN_ANGLE = 180 * (3 - Math.sqrt(5));

/** The part of the largest chroma that a screen can show for the hue. */
const SATURATION = 0.95;
const LIGHTNESS = { light: 0.5, dark: 0.74 };

/** Converts an OKLCH color to linear sRGB. Values outside 0 to 1 are not in sRGB. */
export function linearRgb(lightness: number, chroma: number, hue: number) {
  const angle = (hue * Math.PI) / 180;
  const a = chroma * Math.cos(angle);
  const b = chroma * Math.sin(angle);
  const l = (lightness + 0.3963377774 * a + 0.2158037573 * b) ** 3;
  const m = (lightness - 0.1055613458 * a - 0.0638541728 * b) ** 3;
  const s = (lightness - 0.0894841775 * a - 1.291485548 * b) ** 3;
  return [
    4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s,
    -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s,
    -0.0041960863 * l - 0.7034186147 * m + 1.707614701 * s
  ] as const;
}

function largestChroma(lightness: number, hue: number) {
  let [low, high] = [0, 0.4];
  while (high - low > 0.0005) {
    const middle = (low + high) / 2;
    const isShown = linearRgb(lightness, middle, hue).every(
      value => value >= 0 && value <= 1
    );
    if (isShown) low = middle;
    else high = middle;
  }
  return low;
}

export function hueColor(hue: number, mode: keyof typeof LIGHTNESS) {
  const lightness = LIGHTNESS[mode];
  const chroma = SATURATION * largestChroma(lightness, hue);
  return { lightness, chroma, hue };
}

function hueStyle(hue: number) {
  const css = (mode: keyof typeof LIGHTNESS) => {
    const { lightness, chroma } = hueColor(hue, mode);
    return `oklch(${lightness} ${chroma.toFixed(4)} ${hue.toFixed(2)})`;
  };
  return { "--theme-light": css("light"), "--theme-dark": css("dark") };
}

export type ThemeColor = ReturnType<typeof hueStyle>;

export const themeHue = (position: number) => (position * GOLDEN_ANGLE) % 360;

/**
 * The style that sets the color of a theme from its position in the subject. In this
 * element, `app.scss` sets --theme and --on-theme for the present mode.
 */
export const themeColor = (position: number) => hueStyle(themeHue(position));

/**
 * The color of a subject. It uses the id, so that the color does not change when the
 * user sorts the list.
 */
export const subjectColor = ({ id }: { id: number }) => themeColor(id - 1);
