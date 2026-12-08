export const languages={en:"English",hi:"हिंदी",awa:"अवधी"};
const dictionary={
  hi:["अवलोकन","परियोजना मानचित्र","परियोजनाएँ","जोखिम रडार","वित्त","एआई सहायक","डेटा केंद्र","रिपोर्ट","खोजें","सहायक खोलें","निगरानी कार्यक्षेत्र"],
  awa:["एक नजर","परियोजना क नक्शा","परियोजना","जोखिम क हाल","खरचा","एआई सहायक","डेटा केंद्र","रपट","खोजा","सहायक खोला","निगरानी क काम"]
};
const keys=["Overview","Project Map","Projects","Risk Radar","Financials","AI Assistant","Data Centre","Reports","Search","AI Copilot","Monitoring workspace"];
const workspaceLabels={
  "Intelligence & operations":["विश्लेषण और संचालन","जानकारी अउ संचालन"],
  "District intelligence":["ज़िला विश्लेषण","जिला क जानकारी"],
  "Handover monitoring":["हस्तांतरण निगरानी","हस्तांतरण क निगरानी"],
  "Priority queue":["प्राथमिकता सूची","जरूरी काम क सूची"],
  "Filters":["फ़िल्टर","छँटाई"],
  "Map legend":["मानचित्र संकेत","नक्शा क संकेत"],
  "Open Risk Radar":["जोखिम रडार खोलें","जोखिम रडार खोला"],
  "Review history":["समीक्षा इतिहास","समीक्षा क इतिहास"],
  "Portfolio investigations":["पोर्टफ़ोलियो जाँच","परियोजना जाँच"],
  "Uttar Pradesh":["उत्तर प्रदेश","उत्तर प्रदेश"],
  "More filters":["अन्य फ़िल्टर","अउर छँटाई"],
  "Project register":["परियोजना रजिस्टर","परियोजना रजिस्टर"],
  "Show all columns":["सभी कॉलम दिखाएँ","सब कॉलम देखावा"],
  "Compact columns":["मुख्य कॉलम","मुख्य कॉलम"],
  "Project intelligence":["परियोजना विश्लेषण","परियोजना क जानकारी"],
  "System":["सिस्टम","सिस्टम"],
  "Open full page":["पूरा पृष्ठ खोलें","पूरा पन्ना खोला"]
};
export const localLabel=(language,key)=>dictionary[language]?.[keys.indexOf(key)]??
  (language==="hi"?workspaceLabels[key]?.[0]:language==="awa"?workspaceLabels[key]?.[1]:undefined)??key;
