import {useState} from "react";
import {Bar,BarChart,CartesianGrid,Legend,ResponsiveContainer,Tooltip,XAxis,YAxis} from "recharts";
import {Button,formatMoney} from "../../components/ui";
import {Money} from "./shared";

export default function FinanceChart({rows}) {
  const [expanded,setExpanded]=useState(false);
  if(!rows.length) return <p className="muted">Complete comparable amounts are unavailable.</p>;
  const totals=new Map();
  for(const row of rows){
    const district=row.district||"Unrecorded district";
    const current=totals.get(district)||{district,approved_rupees:0,spent_rupees:0};
    current.approved_rupees+=row.approved_rupees;
    current.spent_rupees+=row.spent_rupees;
    totals.set(district,current);
  }
  const sorted=[...totals.values()].sort((a,b)=>b.approved_rupees-a.approved_rupees);
  const visible=expanded?sorted:sorted.slice(0,10);
  return <div className="budget-chart"><p>Districts by approved allocation · ₹ lakh</p>
    <ResponsiveContainer width="100%" height={70+visible.length*42}><BarChart layout="vertical" data={visible} margin={{right:20}}>
      <CartesianGrid strokeDasharray="3 4" horizontal={false}/><XAxis type="number" tickFormatter={value=>(value/100000).toLocaleString("en-IN")}/>
      <YAxis type="category" dataKey="district" width={100} tick={{fontSize:12}} interval={0}/>
      <Tooltip formatter={value=>"₹"+Number(value).toLocaleString("en-IN")}/><Legend verticalAlign="top"/>
      <Bar name="Approved" dataKey="approved_rupees" fill="var(--allocation)" isAnimationActive={false}/>
      <Bar name="Expenditure" dataKey="spent_rupees" fill="var(--primary)" isAnimationActive={false}/>
    </BarChart></ResponsiveContainer>
    {sorted.length>10&&<Button onClick={()=>setExpanded(!expanded)}>{expanded?"Show top 10":"Show all districts"}</Button>}
    <details><summary>District amounts · {formatMoney(visible.reduce((sum,row)=>sum+row.approved_rupees,0))} approved in view</summary>
      <table><thead><tr><th>District</th><th>Approved</th><th>Expenditure</th></tr></thead><tbody>{visible.map(row=><tr key={row.district}><th>{row.district}</th><td><Money value={row.approved_rupees}/></td><td><Money value={row.spent_rupees}/></td></tr>)}</tbody></table></details>
  </div>;
}
