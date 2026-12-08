export const languages={en:"English",hi:"हिंदी",awa:"अवधी"};
const dictionary={
  hi:["अवलोकन","परियोजना मानचित्र","परियोजनाएँ","जोखिम रडार","वित्त","एआई सहायक","डेटा केंद्र","रिपोर्ट","खोजें","सहायक खोलें","निगरानी कार्यक्षेत्र"],
  awa:["एक नजर","परियोजना क नक्शा","परियोजना","जोखिम क हाल","खरचा","एआई सहायक","डेटा केंद्र","रपट","खोजा","सहायक खोला","निगरानी क काम"]
};
const keys=["Overview","Project Map","Projects","Risk Radar","Financials","AI Assistant","Data Centre","Reports","Search","AI Copilot","Monitoring workspace"];
export const localLabel=(language,key)=>dictionary[language]?.[keys.indexOf(key)]??key;
