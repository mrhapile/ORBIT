/** Decorative, code-native archival mark: a decision and its surrounding context. */
export function MemoryIllustration() {
  return (
    <svg className="memory-illustration" viewBox="0 0 520 360" fill="none" aria-hidden="true">
      <g stroke="currentColor" strokeWidth=".8" opacity=".38">
        <ellipse cx="285" cy="180" rx="196" ry="130" transform="rotate(-22 285 180)" />
        <ellipse cx="285" cy="180" rx="196" ry="130" transform="rotate(24 285 180)" />
        <ellipse cx="285" cy="180" rx="155" ry="103" transform="rotate(-22 285 180)" />
        <path d="M40 245H480M40 115H480M145 35V325M408 35V325" strokeDasharray="3 7" />
      </g>
      <path
        d="M55 250C122 249 130 119 202 119S253 245 319 245 356 115 458 115"
        stroke="currentColor"
        strokeWidth="1.8"
        strokeLinecap="round"
      />
      <path
        d="M55 250 202 119 319 245 458 115"
        stroke="currentColor"
        strokeDasharray="4 7"
        opacity=".45"
      />
      <g fill="currentColor">
        <circle cx="55" cy="250" r="5" />
        <circle cx="202" cy="119" r="5" />
        <circle cx="458" cy="115" r="5" />
      </g>
      <circle cx="319" cy="245" r="18" stroke="currentColor" opacity=".6" />
      <circle cx="319" cy="245" r="7" fill="currentColor" />
      <g fill="currentColor" fontSize="11" fontFamily="monospace" opacity=".7">
        <text x="40" y="275">
          01 / INITIAL
        </text>
        <text x="171" y="100">
          02 / REVIEW
        </text>
        <text x="329" y="275">
          03 / APPROVED
        </text>
      </g>
    </svg>
  );
}
