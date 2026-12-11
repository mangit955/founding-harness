import { useCallback, useRef } from "react";

const SVG_NS = "http://www.w3.org/2000/svg";
const NEUTRAL_CHANNEL = 128;
const CHANNEL_RANGE = 127;

export type GlassOptions = { bend?: number; blur?: number; rim?: number };

const DEFAULTS: Required<GlassOptions> = { bend: 32, blur: 2.5, rim: 18 };

const refractionSupported = () =>
  typeof navigator !== "undefined" && /Chrome\/\d/.test(navigator.userAgent) && !/\bCriOS\//.test(navigator.userAgent);

let defs: SVGSVGElement | null = null;
let nextId = 0;

function filterHost(): SVGSVGElement {
  if (defs?.isConnected) return defs;
  defs = document.createElementNS(SVG_NS, "svg");
  defs.setAttribute("aria-hidden", "true");
  defs.setAttribute("width", "0");
  defs.setAttribute("height", "0");
  defs.style.position = "absolute";
  document.body.appendChild(defs);
  return defs;
}

function edgeNormal(x: number, y: number, width: number, height: number, radius: number) {
  const cx = Math.min(Math.max(x, radius), width - radius);
  const cy = Math.min(Math.max(y, radius), height - radius);
  const dx = x - cx;
  const dy = y - cy;
  const distance = Math.hypot(dx, dy);
  if (distance > 0) return { depth: radius - distance, nx: dx / distance, ny: dy / distance, outside: distance > radius };
  const toEdge = [x, width - 1 - x, y, height - 1 - y];
  const nearest = Math.min(...toEdge);
  const side = toEdge.indexOf(nearest);
  const normals: [number, number][] = [
    [-1, 0],
    [1, 0],
    [0, -1],
    [0, 1],
  ];
  const [nx, ny] = normals[side] ?? [0, 0];
  return { depth: radius + nearest, nx, ny, outside: false };
}

const MAP_CACHE_LIMIT = 64;
const maps = new Map<string, string>();

function displacementMap(width: number, height: number, radius: number, rim: number): string {
  const key = `${width}:${height}:${radius}:${rim}`;
  const cached = maps.get(key);
  if (cached !== undefined) return cached;
  const url = drawMap(width, height, radius, rim);
  if (maps.size >= MAP_CACHE_LIMIT) maps.clear();
  maps.set(key, url);
  return url;
}

function drawMap(width: number, height: number, radius: number, rim: number): string {
  const canvas = document.createElement("canvas");
  canvas.width = width;
  canvas.height = height;
  const context = canvas.getContext("2d");
  if (!context) return "";
  const image = context.createImageData(width, height);
  for (let y = 0; y < height; y++) {
    for (let x = 0; x < width; x++) {
      const { depth, nx, ny, outside } = edgeNormal(x, y, width, height, radius);
      const strength = outside || depth >= rim ? 0 : (1 - Math.max(depth, 0) / rim) ** 2;
      const at = (y * width + x) * 4;
      image.data[at] = NEUTRAL_CHANNEL + nx * strength * CHANNEL_RANGE;
      image.data[at + 1] = NEUTRAL_CHANNEL + ny * strength * CHANNEL_RANGE;
      image.data[at + 2] = NEUTRAL_CHANNEL;
      image.data[at + 3] = 255;
    }
  }
  context.putImageData(image, 0, 0);
  return canvas.toDataURL();
}

function buildFilter(id: string, width: number, height: number, radius: number, options: Required<GlassOptions>) {
  const filter = document.createElementNS(SVG_NS, "filter");
  filter.id = id;
  for (const [name, value] of Object.entries({ x: 0, y: 0, width, height })) filter.setAttribute(name, String(value));
  filter.setAttribute("filterUnits", "userSpaceOnUse");
  filter.setAttribute("color-interpolation-filters", "sRGB");
  const map = displacementMap(width, height, radius, Math.min(options.rim, radius + 4));
  filter.innerHTML =
    `<feGaussianBlur in="SourceGraphic" stdDeviation="${options.blur}" result="soft"/>` +
    `<feImage href="${map}" x="0" y="0" width="${width}" height="${height}" result="map"/>` +
    `<feDisplacementMap in="soft" in2="map" scale="${options.bend}" xChannelSelector="R" yChannelSelector="G" result="bent"/>` +
    `<feColorMatrix in="bent" type="saturate" values="1.5"/>`;
  return filter;
}

export function useGlass<T extends HTMLElement>(options: GlassOptions = {}) {
  const settings = { ...DEFAULTS, ...options };
  const key = `${settings.bend}:${settings.blur}:${settings.rim}`;
  const cleanup = useRef<(() => void) | null>(null);

  return useCallback(
    (element: T | null) => {
      cleanup.current?.();
      cleanup.current = null;
      if (!element || !refractionSupported()) return;
      const id = `glass-${nextId++}`;
      let filter: SVGFilterElement | null = null;
      let size = "";
      const apply = () => {
        const width = Math.round(element.offsetWidth);
        const height = Math.round(element.offsetHeight);
        if (!width || !height || `${width}x${height}` === size) return;
        size = `${width}x${height}`;
        const radius = Math.min(parseFloat(getComputedStyle(element).borderTopLeftRadius) || height / 2, height / 2, width / 2);
        filter?.remove();
        filter = buildFilter(id, width, height, radius, settings);
        filterHost().appendChild(filter);
        element.style.setProperty("backdrop-filter", `url(#${id})`);
        element.style.setProperty("-webkit-backdrop-filter", `url(#${id})`);
      };
      apply();
      const observer = new ResizeObserver(apply);
      observer.observe(element);
      cleanup.current = () => {
        observer.disconnect();
        filter?.remove();
        element.style.removeProperty("backdrop-filter");
        element.style.removeProperty("-webkit-backdrop-filter");
      };
    },
    [key],
  );
}
