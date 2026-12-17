// Decorative SVG scenery for choice-card options.
import type { ReactNode } from "react";

interface ChoiceArtProps {
  art?: string;
  accent?: string;
}

// Pick the SVG scene (river/ridge/lake/city/...) for an option.
export function ChoiceArt({ art = "river", accent = "emerald" }: ChoiceArtProps): ReactNode {
  return (
    <div className={`choice-art choice-art--${accent}`} aria-hidden="true">
      <svg viewBox="0 0 160 92" preserveAspectRatio="xMidYMid slice">
        <rect width="160" height="92" className="art-sky" />
        <circle cx="118" cy="25" r="12" className="art-sun" />
        {art === "river" && (
          <>
            <path d="M0 64 34 30l28 24 20-18 44 34v22H0Z" className="art-hill-back" />
            <path d="M0 72c30-16 48 4 78-8s52-4 82 6v22H0Z" className="art-hill-front" />
            <path d="M58 92c8-20 17-30 27-43 9 14 19 25 31 43Z" className="art-water" />
            <path d="M70 82c6 2 13 2 19 0M76 71c4 1 8 1 12 0" className="art-water-line" />
          </>
        )}
        {art === "ridge" && (
          <>
            <path d="M0 70 28 42l17 13 31-32 28 30 22-19 34 36v22H0Z" className="art-hill-back" />
            <path d="M0 78c28-13 50-2 78-10s56-13 82-2v26H0Z" className="art-hill-front" />
            <path d="m76 23 7 8-9 4-8-5Z" className="art-snow" />
          </>
        )}
        {art === "lake" && (
          <>
            <path d="M0 62 32 36l22 17 24-24 30 28 24-18 28 21v32H0Z" className="art-hill-back" />
            <path d="M0 70c30-8 50 4 80 0s50-8 80 2v20H0Z" className="art-water" />
            <path d="M50 79c18 3 42 3 62-1M68 86c12 1 22 1 32-1" className="art-water-line" />
            <path d="M22 64c8 6 12 2 19 7-9 3-16 1-24-1Z" className="art-hill-front" />
          </>
        )}
        {art === "peak" && (
          <>
            <path d="M0 74 36 26l32 36 24-26 42 44v12H0Z" className="art-hill-back" />
            <path d="m36 26 9 10-10 5-9-7Z" className="art-snow" />
            <path d="M0 82c30-10 55 0 85-5s49-3 75 3v12H0Z" className="art-hill-front" />
          </>
        )}
        {art === "city" && (
          <>
            <path d="M0 72h24V48h18v24h16V38h22v34h20V52h20v20h20V60h20v32H0Z" className="art-hill-back" />
            <path d="M0 82h160v10H0Z" className="art-hill-front" />
            <g className="art-windows">
              <path d="M54 47h5v5h-5zM64 47h5v5h-5zM85 46h5v5h-5zM95 55h5v5h-5zM112 59h5v5h-5z" />
            </g>
          </>
        )}
        {art === "dunes" && (
          <>
            <circle cx="42" cy="27" r="13" className="art-sun" />
            <path d="M0 70c24-22 44-24 66-8 24-22 60-26 94-4v34H0Z" className="art-hill-back" />
            <path d="M0 80c30-17 62-10 92-2 22 6 44 2 68-6v20H0Z" className="art-hill-front" />
          </>
        )}
      </svg>
    </div>
  );
}
