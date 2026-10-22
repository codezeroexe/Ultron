// Ultron orb: point sphere, cube core, sparks, task mode, bloom. Drawn on a 2D canvas.
// ---------- orb renderer (concept 5: point sphere, cube core, sparks, task mode) ----------
const PAL=["#E24B4A","#F09595","#A32D2D","#FCEBEB"],AMB=["#EF9F27","#FAC775","#FAEEDA"];
const MOOD={calm:{sp:1,rip:1,spark:1},cold:{sp:.45,rip:.55,spark:.4},amused:{sp:1.6,rip:1.5,spark:1.8}};
function fib(n){const a=[],g=Math.PI*(3-Math.sqrt(5));for(let i=0;i<n;i++){const y=1-2*(i+.5)/n,r=Math.sqrt(1-y*y);a.push([Math.cos(i*g)*r,y,Math.sin(i*g)*r])}return a}
const OUT=fib(1500),INN=fib(420);
const V=[[-1,-1,-1],[1,-1,-1],[1,1,-1],[-1,1,-1],[-1,-1,1],[1,-1,1],[1,1,1],[-1,1,1]],E=[[0,1],[1,2],[2,3],[3,0],[4,5],[5,6],[6,7],[7,4],[0,4],[1,5],[2,6],[3,7]];
function rot(p,ay,ax,az=0){let[a,b,c]=p;let c1=Math.cos(ay),s1=Math.sin(ay);[a,c]=[a*c1+c*s1,-a*s1+c*c1];let c2=Math.cos(ax),s2=Math.sin(ax);[b,c]=[b*c2-c*s2,b*s2+c*c2];let c3=Math.cos(az),s3=Math.sin(az);[a,b]=[a*c3-b*s3,a*s3+b*c3];return[a,b,c]}
class Orb{
  constructor(cv,scale){this.cv=cv;this.out=cv.getContext("2d");this.off=document.createElement("canvas");this.off.width=cv.width;this.off.height=cv.height;this.x=this.off.getContext("2d");this.lo=document.createElement("canvas");this.lo.width=this.lo.height=Math.round(cv.width/4);this.lx=this.lo.getContext("2d");this.S=scale;this.state="idle";this.mood="calm";this.env=0;this.envT=0;this.energy=.1;this.task=0;this.prog=0;this.sparks=[];
    this.sats=[0,1,2].map(i=>({tilt:[.9,-.6,.2][i],ph:i*2.09,sp:[1.1,.8,1.4][i],trail:[]}));this.streams=Array.from({length:50},()=>({a:Math.random()*6.283,r:Math.random(),s:.4+Math.random()*.8}))}
  resize(){const c=this.cv;this.off.width=this.off.height=c.width;this.lo.width=this.lo.height=Math.round(c.width/4)}  // after the canvas backing size changes
  draw(t){const k=Math.min(4,this.lt==null?1:(t-this.lt)*60);this.lt=t;const x=this.x,W=this.cv.width,H=this.cv.height,cx=W/2,cy=H/2,R=W*this.S,m=MOOD[this.mood],isT=this.state==="task",p=PAL;
    const tgt=this.state==="speak"?1:this.state==="listen"?.45:this.state==="think"?.55:isT?.6:.12;this.energy+=(tgt-this.energy)*Math.min(1,.04*k);this.think=(this.think||0)+((this.state==="think"?1:0)-(this.think||0))*Math.min(1,.08*k);this.appr=(this.appr||0)+((this.approval?1:0)-(this.appr||0))*Math.min(1,.06*k);const K=this.think;this.task+=((isT?1:0)-this.task)*Math.min(1,.05*k);
    if(this.ext!=null){const g=this.state==="speak"?Math.min(1,this.ext*1.6):this.state==="listen"?Math.min(.4,this.ext):0;this.env+=(g-this.env)*Math.min(1,(g>this.env?.45:.18)*k)}else{this.envT-=k/60;if(this.envT<=0){this.envT=.07+Math.random()*.16;this.env=this.state==="speak"?.25+Math.random()*.75:this.state==="listen"?.08+Math.random()*.2:isT?.15:.03}}
    const e=this.env*this.energy;x.clearRect(0,0,W,H);x.globalCompositeOperation="lighter";
    const g=x.createRadialGradient(cx,cy,R*.2,cx,cy,R*1.9);g.addColorStop(0,(isT?AMB[0]:p[0])+"38");g.addColorStop(1,"transparent");x.fillStyle=g;x.fillRect(0,0,W,H);
    const sp=m.sp*(.4+this.energy)*(1+K*1.4),ay=t*.3*sp,ax=.35+Math.sin(t*.3)*.12,scanY=Math.sin(t*1.6)*1.1,breathe=(1+Math.sin(t*1.2)*.015+e*.07)*(1-K*(.05+Math.sin(t*5)*.015)),pts=[];
    for(const q of INN){const r=rot([q[0]*R*.62,q[1]*R*.62,q[2]*R*.62],-ay*1.6,ax+.4);pts.push([r[0],r[1],r[2],0,1,0])}
    for(const q of OUT){const n=Math.sin(q[0]*4+t*3*m.rip)*Math.sin(q[1]*5-t*2.4*m.rip)*Math.sin(q[2]*3+t*1.7);const rr=R*breathe*(1+n*.24*e*m.rip);const r=rot([q[0]*rr,q[1]*rr,q[2]*rr],ay,ax);pts.push([r[0],r[1],r[2],n,0,Math.exp(-((q[1]-scanY)**2)/.004)*this.task])}
    if(this.state==="speak"&&Math.random()<e*.9*m.spark*k)for(let k=0;k<1+Math.floor(e*4*m.spark);k++)this.sparks.push({q:OUT[Math.floor(Math.random()*OUT.length)],ay,ax,d:1.02,v:.006+Math.random()*.012*e,life:1});
    this.sparks=this.sparks.filter(s=>(s.life-=.018*k)>0);pts.sort((a,b)=>a[2]-b[2]);
    const dot=(q)=>{const d=(q[2]/R+1)/2,u=W/400;if(q[4]){x.globalAlpha=.12+d*.4;x.fillStyle=p[1];x.fillRect(cx+q[0]-.7*u,cy+q[1]-.7*u,1.4*u,1.4*u);return}
      const hot=q[3]*e>.22,band=q[5]>.3;x.globalAlpha=band?.95:.1+d*.7;x.fillStyle=band?AMB[1]:hot?p[3]:d>.6?p[1]:p[0];const s=(band?2.6:hot?2.4:.8+d*1.5)*u;x.fillRect(cx+q[0]-s/2,cy+q[1]-s/2,s,s)};
    pts.filter(q=>q[2]<0).forEach(dot);
    const cs=R*.24*(1+e*.35+this.task*.1),cr=t*(.6+this.task*1.2+K*2.4)*m.sp;
    const cg=x.createRadialGradient(cx,cy,0,cx,cy,cs*2.6);cg.addColorStop(0,K>.3?"#FFFFFF":p[3]+"cc");cg.addColorStop(.35,(isT?AMB[0]:p[0])+"88");cg.addColorStop(1,"transparent");x.fillStyle=cg;x.beginPath();x.arc(cx,cy,cs*2.6,0,6.283);x.fill();
    const cube=(size,a1,a2,a3,col,w,al,lit)=>{const v=V.map(q=>rot([q[0]*size,q[1]*size,q[2]*size],a1,a2,a3));E.forEach(([i,j],k)=>{const on=lit!=null&&k<lit;x.strokeStyle=on?AMB[1]:col;x.lineWidth=(on?w+1:w)*W/400;x.globalAlpha=on?.95:al*(.55+.45*((v[i][2]+v[j][2])/(4*size)+.5));x.beginPath();x.moveTo(cx+v[i][0],cy+v[i][1]);x.lineTo(cx+v[j][0],cy+v[j][1]);x.stroke()})};
    const lit=isT?Math.min(12,Math.floor(this.prog*12)):null;
    cube(cs,cr,cr*.7+.6,cr*.3,isT?AMB[0]:p[0],1.6,.95,lit);cube(cs*.5,-cr*1.4,-cr+.3,.4,p[3],1,.7,null);
    pts.filter(q=>q[2]>=0).forEach(dot);
    this.sparks.forEach(s=>{s.d+=s.v*k;const r=rot([s.q[0]*R*s.d,s.q[1]*R*s.d,s.q[2]*R*s.d],s.ay,s.ax);if(r[2]<-R*.3)return;x.globalAlpha=s.life*.9;x.fillStyle=s.life>.6?p[3]:p[1];const z=(1+s.life*1.6)*W/400;x.fillRect(cx+r[0]-z/2,cy+r[1]-z/2,z,z)});
    if(this.task>.02){const T=this.task;
      this.streams.forEach(s=>{s.r+=.006*s.s*k;if(s.r>1){s.r=0;s.a=Math.random()*6.283}const rr=R*.25+s.r*R*1.3,a=s.a+s.r*2.2;x.globalAlpha=T*(1-s.r)*.9;x.fillStyle=AMB[1];const z=2*W/400;x.fillRect(cx+Math.cos(a)*rr-z/2,cy+Math.sin(a)*rr*.9-z/2,z,z)});
      this.sats.forEach((s,i)=>{const a=t*s.sp*m.sp+s.ph,q=rot([Math.cos(a)*R*1.38,0,Math.sin(a)*R*1.38],0,s.tilt),sx=cx+q[0],sy=cy+q[1],fr=q[2]>0;s.trail.push([sx,sy]);while(s.trail.length>Math.max(4,26/k))s.trail.shift();
        x.strokeStyle=AMB[0];x.lineWidth=1.5*W/400;x.beginPath();s.trail.forEach((p2,k)=>{x.globalAlpha=T*k/26*.7;k?x.lineTo(p2[0],p2[1]):x.moveTo(p2[0],p2[1])});x.stroke();
        const on=Math.floor(t*.7)%3===i;x.globalAlpha=T*(fr?1:.45);x.fillStyle=on?AMB[2]:AMB[0];x.beginPath();x.arc(sx,sy,(on?5:3.5)*W/400,0,6.283);x.fill()})}
    if(this.appr>.02){const A=this.appr,pulse=.55+.45*Math.sin(t*3),n=7;x.strokeStyle="#CFE6FF";x.fillStyle="#EAF4FF";x.lineWidth=1.2*W/400;
      for(let i=0;i<n;i++){const fx=(i-(n-1)/2)/((n-1)/2)*.8,sx=cx+fx*R*breathe+Math.sin(t*.9+i)*W/200,sy=cy-Math.sqrt(1-fx*fx)*R*breathe;
        x.globalAlpha=A*(.25+.5*pulse)*(1-Math.abs(fx)*.4);x.beginPath();x.moveTo(sx,0);x.lineTo(sx,sy);x.stroke();
        x.globalAlpha=A*(.6+.4*pulse);x.beginPath();x.arc(sx,sy,2.2*W/400,0,6.283);x.fill()}}
    x.globalAlpha=1;x.globalCompositeOperation="source-over";this.compose(R*breathe,e,isT)}
  compose(r,e,isT){const o=this.out,W=this.cv.width,cx=W/2,cy=W/2,L=this.lo.width,c0=isT?[239,159,39]:[226,75,74],A=this.appr||0,col=c0.map((v,i)=>Math.round(v+([190,220,255][i]-v)*A*.6)),rgba=a=>`rgba(${col[0]},${col[1]},${col[2]},${a})`;
    o.clearRect(0,0,W,W);o.globalCompositeOperation="lighter";
    const h=o.createRadialGradient(cx,cy,r*.6,cx,cy,r*1.75);h.addColorStop(0,rgba(.16+e*.18));h.addColorStop(.5,rgba(.08+e*.1));h.addColorStop(1,rgba(0));o.fillStyle=h;o.fillRect(0,0,W,W);
    const b=o.createRadialGradient(cx-r*.25,cy-r*.3,r*.05,cx,cy,r*1.02);b.addColorStop(0,rgba(.10));b.addColorStop(.7,rgba(.05));b.addColorStop(.93,rgba(.28+e*.2));b.addColorStop(1,rgba(0));o.fillStyle=b;o.beginPath();o.arc(cx,cy,r*1.02,0,6.283);o.fill();
    o.drawImage(this.off,0,0);
    const lx=this.lx;lx.clearRect(0,0,L,L);lx.filter="blur(3px)";lx.drawImage(this.off,0,0,L,L);lx.filter="none";
    o.globalAlpha=.45+e*.35;o.drawImage(this.lo,0,0,W,W);
    lx.clearRect(0,0,L,L);lx.filter="blur(9px)";lx.drawImage(this.off,0,0,L,L);lx.filter="none";
    o.globalAlpha=.35+e*.3;o.drawImage(this.lo,0,0,W,W);o.globalAlpha=1;
    const s=o.createRadialGradient(cx-r*.38,cy-r*.45,0,cx-r*.38,cy-r*.45,r*.45);s.addColorStop(0,"rgba(255,255,255,.22)");s.addColorStop(1,"rgba(255,255,255,0)");o.fillStyle=s;o.beginPath();o.ellipse(cx-r*.38,cy-r*.45,r*.42,r*.3,-.6,0,6.283);o.fill();
    o.globalCompositeOperation="source-over"}}
