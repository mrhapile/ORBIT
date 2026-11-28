export function Brand({ inverse = false }: { inverse?: boolean }) {
  return (
    <div className={inverse ? "brand brand--inverse" : "brand"} aria-label="Continuum">
      <span className="brand-mark" aria-hidden="true">
        <svg viewBox="0 0 36 36" fill="none">
          <path
            d="M30.5 13C27.5 6.8 20.5 3.7 14 6.2 7.3 8.8 4 16.4 6.7 23c2.6 6.7 10.4 10 17 7.3 3-1.2 5.3-3.4 6.8-6.3"
            stroke="currentColor"
            strokeWidth="3.1"
            strokeLinecap="round"
          />
          <path
            d="M12.5 20.3c.5-4.5 4.9-7.7 9.3-7.1 3.9.6 6.4 4.2 5.4 7.6"
            stroke="currentColor"
            strokeWidth="2.2"
            strokeLinecap="round"
          />
          <circle cx="12.5" cy="20.3" r="2.6" fill="currentColor" />
          <circle cx="30.5" cy="13" r="2.2" fill="currentColor" />
        </svg>
      </span>
      <span>
        Continuum<span className="brand-period">.</span>
      </span>
    </div>
  );
}
