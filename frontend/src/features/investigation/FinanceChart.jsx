import {Bar,BarChart,CartesianGrid,Legend,ResponsiveContainer,Tooltip,XAxis,YAxis} from "recharts";
import {formatMoney} from "../../components/ui";

export default function FinanceChart({rows}) {
  if(!rows.length) return <p className="muted">Complete comparable amounts are unavailable.</p>;
  return <div className="invest-bar-chart" aria-label="Approved and expended budget by project">
    <ResponsiveContainer width="100%" height={290}><BarChart data={rows} margin={{left:15,right:12,bottom:32}}>
      <CartesianGrid strokeDasharray="3 3" vertical={false}/><XAxis dataKey="project_id" angle={-33} textAnchor="end" interval={0} tick={{fontSize:12}}/>
      <YAxis tickFormatter={formatMoney} width={85} tick={{fontSize:12}}/><Tooltip formatter={formatMoney}/><Legend verticalAlign="top"/>
      <Bar name="Approved" dataKey="approved_rupees" fill="#51788b" isAnimationActive={false}/>
      <Bar name="Expenditure" dataKey="spent_rupees" fill="#0c766d" isAnimationActive={false}/>
    </BarChart></ResponsiveContainer>
  </div>;
}

