import {useEffect,useMemo,useState} from "react";
import {GeoJSON,MapContainer,Marker,Popup,Tooltip,useMap} from "react-leaflet";
import L from "leaflet";
import {Crosshair,Minus,Plus} from "lucide-react";
import "leaflet/dist/leaflet.css";
import {categories,districtName,canonicalDistrict} from "./mapModel";
import {Button,IconButton} from "./ui";

function Controls({state,districts,selected,onReset}) {
  const map=useMap();
  const bounds=useMemo(()=>L.geoJSON(state).getBounds(),[state]);
  const district=useMemo(()=>districts.features.find(feature=>districtName(feature)===selected),[districts,selected]);
  useEffect(()=>{
    const observer=new ResizeObserver(()=>map.invalidateSize({pan:false}));
    observer.observe(map.getContainer());
    return ()=>observer.disconnect();
  },[map]);
  useEffect(()=>{
    if(!district) map.closePopup();
    map.fitBounds(district?L.geoJSON(district).getBounds():bounds,
      {padding:district?[44,44]:[24,24],maxZoom:district?9:8,animate:false});
  },[map,bounds,district]);
  function reset() {
    onReset();
    map.closePopup();
    map.fitBounds(bounds,{padding:[24,24],animate:false});
  }
  return <div className="map-controls" aria-label="Map controls">
    <IconButton label="Zoom in" onClick={()=>map.zoomIn(1,{animate:false})}><Plus size={18}/></IconButton>
    <IconButton label="Zoom out" onClick={()=>map.zoomOut(1,{animate:false})}><Minus size={18}/></IconButton>
    <IconButton label="Reset map view" onClick={reset}><Crosshair size={17}/></IconButton>
  </div>;
}

function GroupMarker({group,scorecards,selected,project,onSelect,onProject}) {
  const [marker,setMarker]=useState(null);
  const icon=useMemo(()=>L.divIcon({className:"marker-host",html:"<span>"+group.items.length+"</span>",
    iconSize:[26,26],iconAnchor:[13,13]}),[group.items.length]);
  const exposure=scorecards.filter(row=>row.affected_districts.length===1&&canonicalDistrict(row.affected_districts[0])===group.id&&Number.isSafeInteger(row.rupees_at_risk))
    .map(row=>row.entity_name+" ("+row.entity_type+"): ₹"+row.rupees_at_risk.toLocaleString("en-IN"));
  const description=[group.id,group.items.length+" projects",...Object.entries(group.counts).map(([key,value])=>key+" "+value),"District-wide rupees at risk by entity: "+(exposure.join(", ")||"unavailable")].join(" · ");
  useEffect(()=>{
    const element=marker?.getElement();
    if(!element) return;
    element.dataset.tone=group.tone;
    element.dataset.selected=String(selected);
    element.dataset.project=String(group.items.some(item=>item.project_id===project));
    element.setAttribute("aria-label","Select "+group.id+" district");
    element.setAttribute("aria-description",description);
    const focus=()=>marker.openTooltip(),blur=()=>marker.closeTooltip();
    element.addEventListener("focus",focus);element.addEventListener("blur",blur);
    return ()=>{element.removeEventListener("focus",focus);element.removeEventListener("blur",blur);};
  },[marker,icon,group,selected,project,description]);
  return <Marker ref={setMarker} position={[group.latitude,group.longitude]} icon={icon} title={group.id}
    eventHandlers={{click:()=>onSelect(group.id)}}><Tooltip>{description}</Tooltip><Popup maxWidth={235} autoPanPadding={[12,16]}>
      <strong>{group.id}</strong><p>{group.items.length} synthetic projects · district-level location</p>
      {categories.filter(([key])=>group.counts[key]).map(([key,label])=><div key={key}>{label} · {group.counts[key]}</div>)}
      {group.uncertain>0&&<p>{group.uncertain} projects have an insufficient-evidence milestone.</p>}
      {group.financial>0&&<p>Financial anomalies · {group.financial}</p>}
      <div className="popup-projects">{group.items.map(item=><Button key={item.project_id}
        onClick={()=>{marker.closePopup();onProject(item.project_id);}}>{item.project_id}</Button>)}</div>
    </Popup></Marker>;
}

export default function ProjectMap({state,districts,groups,scorecards=[],selected,project,onSelect,onProject,onReset}) {
  return <div className="map-scene" aria-label="Offline Uttar Pradesh project map">
    <MapContainer center={[27,80.7]} zoom={6} minZoom={4} maxZoom={12} zoomSnap={0.25} zoomControl={false}
      attributionControl={false} scrollWheelZoom={false} zoomAnimation={false} fadeAnimation={false}>
      <GeoJSON data={state} interactive={false} style={{className:"state-outline",weight:1.6,fillOpacity:1}}/>
      <GeoJSON key={selected||"all"} data={districts} style={(feature)=>({
        className:districtName(feature)===selected?"district active":"district",weight:0.8,fillOpacity:0.7})}
        onEachFeature={(feature,layer)=>{
          const label=document.createElement("span");
          label.textContent=districtName(feature);
          layer.bindTooltip(label,{sticky:true});
        }}
        eventHandlers={{click:event=>{if(event.layer?.feature) onSelect(districtName(event.layer.feature));}}}/>
      {groups.map(group=><GroupMarker key={group.id} group={group} scorecards={scorecards} selected={group.id===selected}
        project={project} onSelect={onSelect} onProject={onProject}/>)}
      <Controls state={state} districts={districts} selected={selected} onReset={onReset}/>
    </MapContainer><span className="attribution">Boundary data © geoBoundaries · DataMeet India · Pathways Data</span>
  </div>;
}
