/** Where the vision model's own score falls between "not a fall" and "fall". Not a measured accuracy. */
export function Score({ value, reject, confirm }: { value: number; reject: number; confirm: number }) {
  return (
    <div className="mt-4 max-w-80">
      <div role="img" aria-label={`Model score ${Math.round(value * 100)} of 100`} className="relative h-5">
        <span className="absolute inset-x-0 top-1/2 h-2 -translate-y-1/2 rounded-full bg-line" />
        {[reject, confirm].map((limit) => (
          <span key={limit} className="absolute top-0 h-5 w-0.5 bg-edge" style={{ left: `${limit * 100}%` }} />
        ))}
        <span
          className="absolute top-1/2 size-4 -translate-1/2 rounded-full border-2 border-page bg-ink"
          style={{ left: `clamp(0.5rem, ${value * 100}%, 100% - 0.5rem)` }}
        />
      </div>
      <div className="relative mt-1 flex justify-between text-sm text-soft">
        <span>Not a fall</span>
        {confirm > reject ? (
          <span className="absolute -translate-x-1/2" style={{ left: `${50 * (reject + confirm)}%` }}>
            Unsure
          </span>
        ) : null}
        <span>Fall</span>
      </div>
    </div>
  );
}
