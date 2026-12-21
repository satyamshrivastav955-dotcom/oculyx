/** Where the vision model's own score falls between "not a fall" and "fall". Not a measured accuracy. */
export function Score({ value, reject, confirm }: { value: number; reject: number; confirm: number }) {
  const unsure = confirm > reject;
  return (
    <div className="max-w-72">
      <div
        role="img"
        aria-label={`Model score ${Math.round(value * 100)} of 100`}
        className="relative h-4"
      >
        <span className="absolute inset-x-0 top-1/2 h-1.5 -translate-y-1/2 rounded-full bg-line" />
        {[reject, confirm].map((limit) => (
          <span key={limit} className="absolute top-0 h-4 w-0.5 bg-soft" style={{ left: `${limit * 100}%` }} />
        ))}
        <span
          className="absolute top-1/2 size-3.5 -translate-1/2 rounded-full border-2 border-panel bg-ink"
          style={{ left: `${value * 100}%` }}
        />
      </div>
      <div className="relative mt-0.5 flex justify-between text-xs text-soft">
        <span>Not a fall</span>
        {unsure ? (
          <span className="absolute -translate-x-1/2" style={{ left: `${50 * (reject + confirm)}%` }}>
            Unsure
          </span>
        ) : null}
        <span>Fall</span>
      </div>
    </div>
  );
}
