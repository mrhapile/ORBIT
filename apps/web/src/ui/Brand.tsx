export function Brand({ inverse = false }: { inverse?: boolean }) {
  return (
    <div className={inverse ? "brand brand--inverse" : "brand"} aria-label="Continuum">
      <span className="brand-mark" aria-hidden="true">
        <svg viewBox="0 0 36 36" fill="none">
          <path
            d="M18 3.5 31.5 11v14L18 32.5 4.5 25V11L18 3.5Z"
            stroke="currentColor"
            strokeWidth="1.7"
          />
          <path
            d="M11.5 14.3 18 10.6l6.5 3.7v7.4L18 25.4l-6.5-3.7v-7.4Z"
            stroke="currentColor"
            strokeWidth="1.7"
          />
          <path
            d="M18 3.5v7.1m13.5.4-7 3.3m7 10.7-7-3.3M18 32.5v-7.1M4.5 25l7-3.3M4.5 11l7 3.3"
            stroke="currentColor"
            strokeWidth="1.7"
          />
        </svg>
      </span>
      <span>
        Continuum<span className="brand-period">.</span>
      </span>
    </div>
  );
}
