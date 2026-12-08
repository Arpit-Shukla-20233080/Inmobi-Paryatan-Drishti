export function Meter({meter}) {
  if(!meter)return <p>Verification meter unavailable.</p>;
  return <div><p>{meter.verified_claims} verified · {meter.stripped_claims} stripped · Exact rupees {meter.rupee_exact?"verified":"unconfirmed"}</p>
    {meter.blocked_statements?.length>0&&<><strong>Blocked statements</strong><ul>{meter.blocked_statements.map((item,i)=><li key={i}>{item}</li>)}</ul></>}</div>;
}
