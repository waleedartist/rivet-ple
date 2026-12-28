"""Unit-aware quantity checks. Explicit limits and no averaging of local failures."""
from decimal import Decimal as D, ROUND_CEILING

def required_count(area,coverage,minimum):
    a,c=map(lambda x:D(str(x)),(area,coverage))
    if not (a.is_finite() and c.is_finite() and a>0 and c>0 and minimum>=1):
        raise ValueError('Invalid sampling plan')
    return max(minimum,int((a/c).to_integral_value(rounding=ROUND_CEILING)))

def quantity(value,unit):
    x=D(str(value))
    if not x.is_finite() or not unit.strip(): raise ValueError('Missing unit or invalid quantity')
    return x,unit

def compare(measure,low=None,high=None):
    x,unit=measure
    if low is None and high is None: raise ValueError('No bounds')
    if any(b is not None and b[1]!=unit for b in (low,high)):raise ValueError('Unit mismatch')
    if low and high and low[0]>high[0]: raise ValueError('Reversed bounds')
    return (low is None or x>=low[0]) and (high is None or x<=high[0])

def correspondence(placed,reference,verified=False):
    if not placed or not reference: return 'MISSING'
    if not verified: return 'UNVERIFIED'
    return 'MATCH' if placed.strip().casefold()==reference.strip().casefold() else 'CONFLICT'
