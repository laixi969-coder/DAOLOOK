"use strict";
// The optional first-party journey carries no form fields or generated content.
const trackExperience = (() => {
  const sent = new Set();
  return (lane,event="visit")=>{
    if(navigator.doNotTrack==="1" || navigator.globalPrivacyControl || !["discover","overseas","remakes"].includes(lane))return;
    const key=lane+":"+event;
    if(sent.has(key))return;
    try {
      const storageKey="daolook-visit";
      let visitor=localStorage.getItem(storageKey);
      if(!/^[0-9a-f]{32}$/.test(visitor)) {
        visitor=crypto.randomUUID().replaceAll("-","");
        localStorage.setItem(storageKey,visitor);
      }
      sent.add(key);
      fetch("/api/experience",{method:"POST",headers:{"Content-Type":"application/json"},
        body:JSON.stringify({lane,event,visitor}),keepalive:true}).catch(()=>sent.delete(key));
    }catch{}
  };
})();
