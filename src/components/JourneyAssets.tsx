import React from 'react';

export const ContainerStackSVG: React.FC<{ className?: string }> = ({ className = '' }) => (
  <svg viewBox="0 0 360 270" fill="none" className={className} aria-hidden="true">
    {/* Ground shadow */}
    <rect x="20" y="254" width="320" height="8" fill="#050A14" fillOpacity="0.14" />

    {/* Bottom Left: Industrial Blue Container */}
    <g transform="translate(24, 174)">
      <rect width="150" height="78" fill="#0052CC" stroke="#050A14" strokeWidth="1.5" />
      {Array.from({ length: 14 }).map((_, i) => (
        <line
          key={`bl-${i}`}
          x1={10 + i * 10}
          y1="6"
          x2={10 + i * 10}
          y2="72"
          stroke="#003D99"
          strokeWidth="2.5"
        />
      ))}
      <rect x="8" y="8" width="44" height="14" fill="#050A14" fillOpacity="0.35" />
      <text x="12" y="18" fill="#F5F4F0" fontSize="8" fontFamily="JetBrains Mono, monospace">
        EXP-01
      </text>
    </g>

    {/* Bottom Right: Terracotta Red Container */}
    <g transform="translate(182, 174)">
      <rect width="150" height="78" fill="#B62925" stroke="#050A14" strokeWidth="1.5" />
      {Array.from({ length: 14 }).map((_, i) => (
        <line
          key={`br-${i}`}
          x1={10 + i * 10}
          y1="6"
          x2={10 + i * 10}
          y2="72"
          stroke="#8E1E1B"
          strokeWidth="2.5"
        />
      ))}
      <rect x="8" y="8" width="44" height="14" fill="#050A14" fillOpacity="0.35" />
      <text x="12" y="18" fill="#F5F4F0" fontSize="8" fontFamily="JetBrains Mono, monospace">
        CUS-04
      </text>
    </g>

    {/* Middle Left: Deep Navy Container */}
    <g transform="translate(24, 92)">
      <rect width="150" height="78" fill="#0F294A" stroke="#050A14" strokeWidth="1.5" />
      {Array.from({ length: 14 }).map((_, i) => (
        <line
          key={`ml-${i}`}
          x1={10 + i * 10}
          y1="6"
          x2={10 + i * 10}
          y2="72"
          stroke="#091A30"
          strokeWidth="2.5"
        />
      ))}
      <rect x="8" y="8" width="48" height="14" fill="#F5F4F0" fillOpacity="0.15" />
      <text x="12" y="18" fill="#F5F4F0" fontSize="8" fontFamily="JetBrains Mono, monospace">
        FWD-02
      </text>
    </g>

    {/* Middle Right: Terracotta Red Container */}
    <g transform="translate(182, 92)">
      <rect width="150" height="78" fill="#B62925" stroke="#050A14" strokeWidth="1.5" />
      {Array.from({ length: 14 }).map((_, i) => (
        <line
          key={`mr-${i}`}
          x1={10 + i * 10}
          y1="6"
          x2={10 + i * 10}
          y2="72"
          stroke="#8E1E1B"
          strokeWidth="2.5"
        />
      ))}
      <rect x="8" y="8" width="48" height="14" fill="#050A14" fillOpacity="0.35" />
      <text x="12" y="18" fill="#F5F4F0" fontSize="8" fontFamily="JetBrains Mono, monospace">
        SHP-05
      </text>
    </g>

    {/* Top Right: Steel Grey Container */}
    <g transform="translate(182, 10)">
      <rect width="150" height="78" fill="#1E293B" stroke="#050A14" strokeWidth="1.5" />
      {Array.from({ length: 14 }).map((_, i) => (
        <line
          key={`tr-${i}`}
          x1={10 + i * 10}
          y1="6"
          x2={10 + i * 10}
          y2="72"
          stroke="#0F172A"
          strokeWidth="2.5"
        />
      ))}
      <rect x="8" y="8" width="48" height="14" fill="#F5F4F0" fillOpacity="0.15" />
      <text x="12" y="18" fill="#F5F4F0" fontSize="8" fontFamily="JetBrains Mono, monospace">
        TRN-03
      </text>
    </g>
  </svg>
);

export const ReachStackerSVG: React.FC<{ className?: string }> = ({ className = '' }) => (
  <svg viewBox="0 0 380 280" fill="none" className={className} aria-hidden="true">
    {/* Ground shadow */}
    <rect x="30" y="258" width="230" height="8" fill="#050A14" fillOpacity="0.16" />

    {/* Boom Assembly */}
    <g>
      {/* Hydraulic cylinder */}
      <line x1="150" y1="196" x2="245" y2="108" stroke="#1E293B" strokeWidth="9" />
      <line x1="205" y1="145" x2="256" y2="98" stroke="#94A3B8" strokeWidth="5" />

      {/* Main Telescopic Boom */}
      <polygon points="62,188 76,208 320,62 308,45" fill="#111824" stroke="#050A14" strokeWidth="1.5" />
      <polygon points="180,120 188,133 336,44 328,32" fill="#1E293B" stroke="#050A14" strokeWidth="1.2" />
      {/* Stencil along boom */}
      <text
        x="155"
        y="144"
        fill="#F5F4F0"
        fontSize="9"
        fontWeight="700"
        fontFamily="JetBrains Mono, monospace"
        transform="rotate(-31 155 144)"
        opacity="0.85"
      >
        LOGICONNECT REACH
      </text>

      {/* Spreader Head */}
      <rect x="315" y="34" width="38" height="14" fill="#050A14" />
      <line x1="334" y1="48" x2="334" y2="62" stroke="#050A14" strokeWidth="4" />
      <rect x="292" y="60" width="84" height="10" fill="#111824" stroke="#050A14" strokeWidth="1.2" />
    </g>

    {/* Chassis Body (Industrial Blue) */}
    <path
      d="M46 196 L198 196 L225 212 L225 236 L42 236 L34 214 Z"
      fill="#0052CC"
      stroke="#050A14"
      strokeWidth="1.8"
    />
    {/* Counterweight stripe */}
    <rect x="38" y="204" width="24" height="24" fill="#050A14" />
    <line x1="42" y1="210" x2="58" y2="210" stroke="#B62925" strokeWidth="3" />

    {/* Operator Cab */}
    <path
      d="M112 196 L124 146 L166 146 L174 196 Z"
      fill="#0B1324"
      stroke="#050A14"
      strokeWidth="1.5"
    />
    <polygon points="128,152 161,152 167,184 120,184" fill="#CBD5E1" fillOpacity="0.85" />

    {/* Heavy Pneumatic Tires */}
    <g>
      <circle cx="76" cy="238" r="24" fill="#111824" stroke="#050A14" strokeWidth="2" />
      <circle cx="76" cy="238" r="11" fill="#475569" />
      <circle cx="76" cy="238" r="4" fill="#050A14" />

      <circle cx="192" cy="236" r="26" fill="#111824" stroke="#050A14" strokeWidth="2" />
      <circle cx="192" cy="236" r="12" fill="#475569" />
      <circle cx="192" cy="236" r="5" fill="#050A14" />
    </g>
  </svg>
);

export const ActiveContainerSVG: React.FC<{ className?: string }> = ({ className = '' }) => (
  <svg viewBox="0 0 320 96" fill="none" className={className} aria-hidden="true">
    {/* White high-cube 40ft container */}
    <rect x="2" y="2" width="316" height="92" fill="#F5F4F0" stroke="#050A14" strokeWidth="2" />
    {/* Top & bottom rails */}
    <rect x="2" y="2" width="316" height="8" fill="#E2E0D8" />
    <rect x="2" y="86" width="316" height="8" fill="#D5D2C8" />
    {/* Vertical corrugations */}
    {Array.from({ length: 28 }).map((_, i) => (
      <line
        key={`ac-${i}`}
        x1={14 + i * 10.5}
        y1="11"
        x2={14 + i * 10.5}
        y2="85"
        stroke="#050A14"
        strokeOpacity="0.18"
        strokeWidth="3"
      />
    ))}
    {/* Corner castings */}
    <rect x="2" y="2" width="10" height="10" fill="#050A14" />
    <rect x="308" y="2" width="10" height="10" fill="#050A14" />
    <rect x="2" y="84" width="10" height="10" fill="#050A14" />
    <rect x="308" y="84" width="10" height="10" fill="#050A14" />
    {/* Branding badge */}
    <rect x="18" y="24" width="128" height="24" fill="#050A14" />
    <text x="26" y="40" fill="#F5F4F0" fontSize="11" fontWeight="700" fontFamily="JetBrains Mono, monospace">
      LC-8492-RTM
    </text>
    <rect x="18" y="54" width="90" height="14" fill="#0052CC" />
    <text x="24" y="64" fill="#FFFFFF" fontSize="8" fontWeight="600" fontFamily="JetBrains Mono, monospace">
      MSCU-482910-4
    </text>
  </svg>
);

export const SemiTruckSideSVG: React.FC<{ className?: string; withContainer?: boolean }> = ({
  className = '',
  withContainer = false,
}) => (
  <svg viewBox="0 0 540 165" fill="none" className={className} aria-hidden="true">
    {/* Road contact shadow */}
    <rect x="16" y="152" width="504" height="7" fill="#050A14" fillOpacity="0.22" />

    {/* Optional loaded white container on trailer */}
    {withContainer && (
      <g transform="translate(22, 16)">
        <rect x="0" y="0" width="336" height="92" fill="#F5F4F0" stroke="#050A14" strokeWidth="2" />
        <rect x="0" y="0" width="336" height="8" fill="#E2E0D8" />
        <rect x="0" y="84" width="336" height="8" fill="#D5D2C8" />
        {Array.from({ length: 30 }).map((_, i) => (
          <line
            key={`tc-${i}`}
            x1={12 + i * 10.6}
            y1="10"
            x2={12 + i * 10.6}
            y2="82"
            stroke="#050A14"
            strokeOpacity="0.16"
            strokeWidth="3"
          />
        ))}
        <rect x="18" y="22" width="132" height="24" fill="#050A14" />
        <text x="26" y="38" fill="#F5F4F0" fontSize="11" fontWeight="700" fontFamily="JetBrains Mono, monospace">
          LC-8492-RTM
        </text>
        <rect x="18" y="52" width="98" height="14" fill="#0052CC" />
        <text x="24" y="62" fill="#FFFFFF" fontSize="8" fontWeight="600" fontFamily="JetBrains Mono, monospace">
          5-PARTY SYNCED
        </text>
      </g>
    )}

    {/* Flatbed Container Chassis */}
    <rect x="20" y="108" width="365" height="12" fill="#111824" stroke="#050A14" strokeWidth="1.5" />
    <rect x="24" y="120" width="130" height="10" fill="#1E293B" />
    {/* Underride guard */}
    <rect x="165" y="122" width="108" height="7" fill="#334155" />

    {/* Tractor Cab (facing right) */}
    <path
      d="M376 122 L376 36 L468 36 L496 76 L510 86 L510 128 L376 128 Z"
      fill="#F5F4F0"
      stroke="#050A14"
      strokeWidth="2"
    />
    {/* Windshield & side window */}
    <polygon points="434,44 466,44 488,76 434,76" fill="#050A14" />
    <rect x="386" y="44" width="38" height="32" fill="#0B1324" />
    {/* Grille & bumper */}
    <rect x="494" y="88" width="16" height="26" fill="#111824" />
    <rect x="374" y="116" width="142" height="14" fill="#050A14" />
    {/* Industrial blue cab stripe */}
    <rect x="378" y="84" width="110" height="6" fill="#0052CC" />

    {/* Trailer 3-axle wheels */}
    {[56, 94, 132].map((cx) => (
      <g key={`tw-${cx}`}>
        <circle cx={cx} cy="136" r="17" fill="#050A14" />
        <circle cx={cx} cy="136" r="8" fill="#94A3B8" />
        <circle cx={cx} cy="136" r="3" fill="#050A14" />
      </g>
    ))}

    {/* Tractor drive + steer wheels */}
    {[352, 392, 474].map((cx) => (
      <g key={`cw-${cx}`}>
        <circle cx={cx} cy="136" r="18" fill="#050A14" />
        <circle cx={cx} cy="136" r="9" fill="#CBD5E1" />
        <circle cx={cx} cy="136" r="3.5" fill="#050A14" />
      </g>
    ))}
  </svg>
);

export const SemiTruckTopSVG: React.FC<{ className?: string }> = ({ className = '' }) => (
  <svg viewBox="0 0 80 220" fill="none" className={className} aria-hidden="true">
    {/* Shadow */}
    <rect x="13" y="8" width="58" height="206" fill="#000000" fillOpacity="0.35" />
    {/* Top-down white 40ft container */}
    <rect x="12" y="6" width="56" height="142" fill="#F5F4F0" stroke="#050A14" strokeWidth="1.5" />
    {Array.from({ length: 16 }).map((_, i) => (
      <line
        key={`tt-${i}`}
        x1="15"
        y1={14 + i * 8}
        x2="65"
        y2={14 + i * 8}
        stroke="#050A14"
        strokeOpacity="0.16"
        strokeWidth="2"
      />
    ))}
    <rect x="26" y="48" width="28" height="58" fill="#0052CC" />
    {/* Coupling gap */}
    <rect x="22" y="148" width="36" height="10" fill="#1E293B" />
    {/* Tractor Cab (facing down) */}
    <rect x="14" y="158" width="52" height="52" fill="#E2E0D8" stroke="#050A14" strokeWidth="1.5" />
    <rect x="18" y="190" width="44" height="12" fill="#050A14" />
    <rect x="18" y="162" width="44" height="18" fill="#1E293B" />
    {/* Headlights */}
    <rect x="16" y="207" width="10" height="3" fill="#FDE68A" />
    <rect x="54" y="207" width="10" height="3" fill="#FDE68A" />
  </svg>
);

export const ContainerShipTopSVG: React.FC<{ className?: string }> = ({ className = '' }) => (
  <svg viewBox="0 0 320 920" fill="none" className={className} aria-hidden="true">
    {/* Hull outer shadow */}
    <path
      d="M44 42 L276 42 L288 120 L288 730 C288 810 210 886 160 908 C110 886 32 810 32 730 L32 120 Z"
      fill="#020611"
      fillOpacity="0.55"
    />
    {/* Main Hull */}
    <path
      d="M48 36 L272 36 L282 118 L282 726 C282 802 206 878 160 898 C114 878 38 802 38 726 L38 118 Z"
      fill="#0B1324"
      stroke="#F5F4F0"
      strokeOpacity="0.25"
      strokeWidth="2"
    />
    {/* Deck plate */}
    <path
      d="M58 54 L262 54 L268 126 L268 720 C268 784 202 850 160 870 C118 850 52 784 52 720 L52 126 Z"
      fill="#111C33"
    />

    {/* Stern Superstructure / Bridge */}
    <rect x="64" y="64" width="192" height="58" fill="#F5F4F0" stroke="#050A14" strokeWidth="2" />
    <rect x="46" y="82" width="228" height="16" fill="#E2E0D8" stroke="#050A14" strokeWidth="1.5" />
    <rect x="82" y="70" width="156" height="8" fill="#050A14" />
    {/* Funnel */}
    <rect x="138" y="48" width="44" height="22" fill="#B62925" stroke="#050A14" strokeWidth="1.5" />
    <rect x="144" y="52" width="32" height="10" fill="#050A14" />

    {/* Container Bays (5 columns × 10 bays, echoing reference video's colorful deck) */}
    {[0, 1, 2, 3, 4, 5, 6, 7, 8, 9].map((row) => {
      const y = 144 + row * 60;
      const palette = [
        ['#0052CC', '#F5F4F0', '#B62925', '#0F294A', '#D97706'],
        ['#B62925', '#0052CC', '#F5F4F0', '#0052CC', '#1E293B'],
        ['#F5F4F0', '#0F294A', '#0052CC', '#B62925', '#F5F4F0'],
        ['#1E293B', '#B62925', '#D97706', '#F5F4F0', '#0052CC'],
      ][row % 4];
      return (
        <g key={`bay-${row}`}>
          {palette.map((color, col) => (
            <rect
              key={`slot-${row}-${col}`}
              x={62 + col * 40}
              y={y}
              width="36"
              height="52"
              fill={color}
              stroke="#050A14"
              strokeWidth="1.2"
            />
          ))}
          {/* Bay walkaway divider */}
          <line x1="56" y1={y + 56} x2="264" y2={y + 56} stroke="#334155" strokeWidth="1.5" />
        </g>
      );
    })}

    {/* Highlighted active LogiConnect Container in Bay 05 */}
    <rect x="142" y="384" width="36" height="52" fill="#FFFFFF" stroke="#1D6FF2" strokeWidth="2.5" />
    <circle cx="160" cy="410" r="5" fill="#0052CC" />

    {/* Bow Anchor / Forecastle */}
    <polygon points="96,760 224,760 160,860" fill="#1E293B" stroke="#F5F4F0" strokeOpacity="0.2" />
    <line x1="160" y1="760" x2="160" y2="860" stroke="#F5F4F0" strokeOpacity="0.3" strokeWidth="1.5" />
  </svg>
);
