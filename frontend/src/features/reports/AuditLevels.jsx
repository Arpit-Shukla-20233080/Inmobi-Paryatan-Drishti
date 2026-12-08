import { Link } from "react-router";
import { Building2, Landmark, MapPinned, ChevronRight } from "lucide-react";
import { useReview } from "../../context";
import { investigationLink } from "../investigation/navigation";

const levels = [
  { level: "state", title: "State audit", icon: Landmark },
  { level: "district", title: "District audit", icon: MapPinned },
  { level: "city", title: "City audit", icon: Building2 },
];

export function AuditLevels() {
  const review = useReview();
  return <section className="audit-levels" aria-label="Create a jurisdiction audit">
    {levels.map(({level, title, icon: Icon}) => (
      <Link key={level} to={investigationLink("/officer/briefs/new/" + level, review)}>
        <Icon size={19} aria-hidden="true"/><span>{title}</span><ChevronRight size={16} aria-hidden="true"/>
      </Link>
    ))}
  </section>;
}
