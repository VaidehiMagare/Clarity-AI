// A folded page and the negative space between its two faces form the mark.

// LOGO AND ILLUSTRATIONS

export function Logo({ size = 34 }) {
  return (
    <svg
      aria-hidden="true"
      width={size}
      height={size}
      viewBox="0 0 40 40"
      fill="none"
    >
      <path
        d="M3 11Q3 8 6 9L17 14Q19 15 19 18V36L5 29Q3 28 3 26Z"
        fill="#5364f5"
      />
      <path
        d="M21 17Q21 15 24 13L35 8Q37 7 37 10V26Q37 28 35 29L21 36Z"
        fill="#8472ff"
      />
      <path d="M21 36L37 20V26Q37 28 35 29Z" fill="#5140d2" />
      <path d="M12 7L20 3L29 7L20 12Z" fill="#72abff" />
    </svg>
  );
}

export function Pdf() {
  return (
    <svg
      className="pdf"
      aria-hidden="true"
      width="31"
      height="36"
      viewBox="0 0 32 36"
      fill="none"
    >
      <path
        d="M6 2H19L28 11V30Q28 34 24 34H6Q3 34 3 31V5Q3 2 6 2Z"
        fill="#fff3f2"
        stroke="#ffadab"
        strokeWidth="1.2"
      />
      <path
        d="M19 2V8Q19 11 22 11H28"
        fill="#ffd9d4"
        stroke="#ffadab"
        strokeWidth="1.2"
      />
      <text
        x="15.5"
        y="26"
        textAnchor="middle"
        fontWeight="800"
        fontFamily="Arial"
        fontSize="10.5"
        fill="#dc4037"
      >
        PDF
      </text>
    </svg>
  );
}

export function Wave() {
  return (
    <svg className="art" viewBox="0 0 600 150" aria-hidden="true">
      <defs>
        <linearGradient id="strand">
          <stop stopColor="#44d9fd" stopOpacity="0" />
          <stop offset=".18" stopColor="#55c8ff" />
          <stop offset=".39" stopColor="#4780ff" />
          <stop offset=".54" stopColor="#4f50ef" />
          <stop offset=".76" stopColor="#9a62fc" />
          <stop offset="1" stopColor="#dd9afd" stopOpacity="0" />
        </linearGradient>
      </defs>
      {Array.from({ length: 70 }, (_, i) => {
        const t = i / 70;
        return (
          <path
            key={i}
            d={`M 4 ${84 + 19 * t} C 89 ${153 - 88 * t}, 132 ${-42 + 198 * t}, 243 ${67 + 26 * t} S 343 ${146 - 202 * t}, 430 ${84 - 28 * t} S 547 ${110 - 54 * t}, 596 ${68 + 16 * t}`}
            fill="none"
            stroke="url(#strand)"
            strokeWidth=".9"
            opacity=".53"
          />
        );
      })}
      {Array.from({ length: 28 }, (_, i) => {
        const t = i / 28;
        return (
          <path
            key={i}
            d={`M 10 ${71 + 20 * t} C 98 ${15 + 32 * t}, 208 ${200 - 102 * t}, 299 ${67 + 35 * t} S 430 ${105 - 121 * t}, 593 92`}
            fill="none"
            stroke="url(#strand)"
            strokeWidth=".9"
            opacity=".38"
          />
        );
      })}
      {[
        [247, 32, 7],
        [258, 19, 3],
        [399, 106, 4],
        [493, 49, 5],
        [122, 116, 3],
      ].map(([x, y, s]) => (
        <path
          key={x}
          transform={`translate(${x} ${y}) scale(${s / 10})`}
          fill={x < 300 ? "#5882ff" : "#9974fb"}
          d="M0 -11Q1 -1 10 0Q1 1 0 11Q-1 1 -10 0Q-1 -1 0 -11"
        />
      ))}
    </svg>
  );
}
