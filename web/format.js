// Amounts as the pages show them. tools/website_pages.py writes them the same way, which tests/test_website.py checks.

export function money(value) {
  const number = Number(value);
  return Number.isFinite(number) ? `$${number.toFixed(2)}` : String(value);
}

export function rateText(wage) {
  if (!wage) return '';
  return money(wage.rate) + (wage.unit && wage.unit !== 'hour' ? ` / ${wage.unit}` : '');
}

// The hourly rate and fringe together, naming what an hourly amount can't hold. Empty for a rate per day.
export function totalText(wage) {
  if (!wage || (wage.unit && wage.unit !== 'hour')) return '';
  const fringe = wage.fringe || {};
  // Decimal strings as whole ten-thousandths, so that sums and halves are exact
  const scaled = (value) => {
    const [whole, fraction = ''] = String(value ?? 0).split('.');
    return BigInt(whole + fraction.padEnd(4, '0').slice(0, 4));
  };
  const rate = scaled(wage.rate);
  const total = (rate + scaled(fringe.fixed)) * 10000n + rate * scaled(fringe.percentage);
  const cents = String((total + 500000n) / 1000000n).padStart(3, '0');
  const periods = [...new Set((fringe.periodic || []).map((periodic) => periodic.period))];
  const others = [...periods.map((period) => `amount per ${period}`), ...(fringe.vacation ? ['vacation'] : [])];
  return [`$${cents.slice(0, -2)}.${cents.slice(-2)}`, ...others].join(' + ');
}

function percentText(fraction) {
  return `${+(Number(fraction) * 100).toFixed(4)}%`;
}

// Months of service as whole years where they are, like '6 months to 5 years', 'under 5 years' and '5 years or more'
function serviceText(tier) {
  const min = tier.service_months_min;
  const max = tier.service_months_max;
  const count = (months) => (months % 12 ? months : months / 12);
  const unit = (months) => (months % 12 ? 'month' : 'year');
  const span = (months) => `${count(months)} ${unit(months)}${count(months) === 1 ? '' : 's'}`;
  if (max == null) return min ? `${span(min)} or more` : 'any service';
  if (!min) return `under ${span(max)}`;
  return unit(min) === unit(max) ? `${count(min)} to ${span(max)}` : `${span(min)} to ${span(max)}`;
}

function vacationText(tiers) {
  const benefit = (tier) => {
    if (tier.percentage != null) return percentText(tier.percentage);
    if (tier.fixed != null) return money(tier.fixed);
    return ['weeks', 'days'].filter((unit) => tier[unit] != null)
      .map((unit) => `${tier[unit]} ${tier[unit] === 1 ? unit.slice(0, -1) : unit}`).join(' ');
  };
  return `vacation: ${tiers.map((tier) => `${benefit(tier)} (${serviceText(tier)})`).join(', ')}`;
}

export function fringeText(wage) {
  const fringe = wage && wage.fringe;
  if (!fringe) return '';
  const parts = [];
  if (fringe.fixed != null) parts.push(money(fringe.fixed));
  if (fringe.percentage != null) parts.push(percentText(fringe.percentage));
  for (const periodic of fringe.periodic || []) parts.push(`${money(periodic.amount)} / ${periodic.period}`);
  if (fringe.vacation) parts.push(vacationText(fringe.vacation));
  return parts.join(' + ');
}
