// 宇宙狀態畫面：12,000 顆粒子在銀河（正常）、黑洞（大量寫入）、水波（找來源）、沙丘（沒在監測）和數字之間變形。
// 省電：粒子全部由顯示卡算；黑洞最重的光線彎曲只算一次；看不到、沒在用就停；跑不順自動換簡單版。不寫硬碟，也不連網。
const Cosmos=(()=>{
const N=12000,PER=2.6,SPD=.44,TILT=.92,ZOOM=.7,DUR=2.5,HOLE={x:0,y:.05,t:.19,r:.27},[GALAXY,BLACK,WAVE,SAND,TEXT]=[0,1,2,3,4];
const COLORS=[[[96,156,255],[255,206,160]],[[255,138,62],[255,222,180]],[[52,200,232],[255,214,130]],[[104,120,160],[196,172,140]]];
const {sin,cos,min,max,PI,random,floor,sqrt,log,exp,pow}=Math,TAU=PI*2,clamp=(v,a=0,b=1)=>min(b,max(a,v)),f=n=>n.toFixed(4);
const gauss=()=>sqrt(-2*log(random()+1e-9))*cos(TAU*random()),calm=matchMedia("(prefers-reduced-motion: reduce)");

const POINTS=`#version 300 es
precision highp float;precision highp int;
layout(location=0)in vec3 R;layout(location=1)in vec2 G;layout(location=2)in vec3 Ga;layout(location=3)in vec2 Gb;layout(location=4)in vec4 F;layout(location=5)in float Ft;layout(location=6)in vec2 Tx;
uniform int V;uniform float t,th,el,size,push;uniform vec2 fit,mouse;uniform vec3 cA,cB,cC,cD;uniform vec4 B[4];uniform int Bn;
out vec4 oP;out float oT;out vec4 v;
const float TAU=6.2831853,PI=3.14159265;vec3 o;float l,tn,fi;
void tilt(vec3 p,float a,float r){float c=cos(a),s=sin(a),Y=p.y*c+p.z*s,Z=-p.y*s+p.z*c,C=cos(r),S=sin(r);o=vec3(p.x*C-Y*S,p.x*S+Y*C,Z);}
void star(float k){o=vec3((R.x*2.-1.)*2.6,(R.y*2.-1.)*1.7,-.8);l=(.06+.5*pow(R.z,6.))*(.65+.35*sin(t*(.6+R.z*2.)+fi))*k;tn=R.z>.8?.6:0.;}
void galaxy(){if(fi>11300.){star(1.);return;}float a=Ga.y+t*.085,b=1.+.012*sin(t*.9);tilt(vec3(cos(a)*Ga.x*b,sin(a)*Ga.x*b,Ga.z),.80+.08*sin(t*.21),.30);l=Gb.x*(.82+.18*sin(t*1.3+fi));tn=Gb.y;}
void hole(){if(fi>11300.){star(.7);return;}
 if(fi<9800.){float q=fract(R.x+th*(.035+.03*R.y)),r=3.4+10.5*pow(1.-q,1.25),an=R.y*TAU+G.x*.05-th*.12-5.2/sqrt(r);tilt(vec3(cos(an)*r*.1134,sin(an)*r*.1134,G.y*.004*r),PI/2.-${f(HOLE.t)},${f(HOLE.r)});
  bool hid=o.z<0.&&length(o.xy)<.39;o.z*=.12;l=hid?0.:(.04+.12*smoothstep(5.,11.,r)+(R.z>.965?.26:0.))*(1.-.45*cos(an))*smoothstep(0.,.12,q)*(1.-smoothstep(.9,1.,q))*(1.-.5*smoothstep(11.,16.,r));tn=clamp(.75-(r-3.4)*.12,0.,1.);}
 else{float an=R.x*TAU-th*.05,r=.297+.05*R.y*R.y;o=vec3(cos(an)*r,sin(an)*r,0.);l=.012*(1.-.6*cos(an));tn=.8;}
 o.xy+=vec2(${f(HOLE.x)},${f(HOLE.y)})/${f(ZOOM)};}
float pk(float d,float w,float k){d/=w;return abs(d)>2.4?0.:exp(-d*d)*cos(d*k);}
float since(vec4 b){return mod(t-b.z/${f(SPD)},${f(PER)});}
void wave(){vec3 p=vec3(0);tn=0.;
 if(fi<9600.){float r=1.36*sqrt((fi+.5)/9600.),a=mod(fi*2.399963,TAU),h=0.,e=0.,ph=mod(t,${f(PER)});p.xy=vec2(cos(a),sin(a))*r;
  for(int n=0;n<3;n++){float q=(ph+float(n)*${f(PER)})*${f(SPD)};h+=pk(r-q,.27,7.2)*(1.15-.45*r)*smoothstep(0.,.12,q);}
  for(int n=0;n<Bn;n++){float u=since(B[n]),d=distance(p.xy,B[n].xy);if(d<.75)e+=pk(d-.05-u*.22,.085,4.6)*exp(-u*.85)*(.35+.65*B[n].w)*(1.-smoothstep(.30,.62,d))*1.35;}
  p.z=h*.115+e*.085;float H=max(0.,h),E=max(0.,e);l=(.12+.62*H*H+.16*H+.95*E*E+.22*E)*(1.-smoothstep(1.05,1.36,r));tn=clamp(E*2.2,0.,1.);}
 else if(fi<11500.){int n=int(fi)%4;bool mid=fi>=11100.;if(!mid&&n>=Bn){star(.7);return;}
  float y=1.-2.*R.y,q=sqrt(1.-y*y),a=(mid?R.z:R.x)*TAU+t*.3;
  if(mid){float u=mod(t,${f(PER)}),r=.055*(1.+.5*exp(-u*2.4));p=vec3(cos(a)*q*r,sin(a)*q*r,.08+y*r);l=.30+.5*exp(-u*2.);}
  else{vec4 b=B[n];float u=since(b),hit=exp(-u*.9)*smoothstep(0.,.10,u),r=(.035+.050*b.w)*(1.+.35*hit);p=vec3(b.x+cos(a)*q*r,b.y+sin(a)*q*r,.10+.07*hit+y*r);l=.12+.42*hit;tn=.95;}}
 else{star(.7);return;}
 tilt(p,${f(TILT)},0.);}
float dune(float x,float z){return .11*sin(x*1.9+z*1.3+.6)+.075*sin(x*3.4-z*2.1+1.9)+.03*sin(x*7.+z*5.);}
void sand(){if(fi<10200.){float q=pow(R.x,.80),z=1.35-q*3.4,x=(R.y*2.-1.)*(2.05+(1.-(z+2.05)/3.4)*2.2),h=dune(x,z),g=(dune(x+.02,z)-dune(x-.02,z))/.04,rp=.5+.5*sin((x*1.2+z*3.)*9.+h*16.);
  o=vec3(x*.92,-.60+h*1.1-z*.15,z);l=(.10+.46*clamp(.28+g*1.7,0.,1.)+.13*rp*rp)*(.60+.40*smoothstep(-2.,.6,z))*(1.-.35*q);tn=clamp(.25+g,0.,1.);}
 else if(fi<10900.){float q=fract(R.z+t*(.018+.02*R.y));o=vec3((R.x*2.-1.)*1.9+q*.5,-.55+.5*R.y*sin(q*PI),(R.y-.3)*1.2);l=.34*sin(q*PI);tn=.6;}
 else if(fi<11400.){float a=R.z*TAU,r=.17*sqrt(R.x);vec2 m=vec2(cos(a),sin(a))*r;o=vec3(.72+m.x,.72+m.y,-.6);l=length(m-vec2(.075,.045))<.155?.02:.44;tn=.35;}
 else{star(.55);o.y=abs(o.y)*.95-.1;}}
void text(){if(fi>11200.){star(.7);return;}float q=mod(Tx.x*.6+Tx.y*.3-t*.7,2.4);o=vec3(Tx.x+(R.z-.5)*.008,Tx.y+(R.x-.5)*.008+.012*sin(t*1.6+Tx.x*4.),.04*sin(t+Tx.x*3.));l=.26+.5*exp(-pow((q-1.2)*7.,2.));tn=.12;}
void main(){fi=float(gl_VertexID);if(V==0)galaxy();else if(V==1)hole();else if(V==2)wave();else if(V==3)sand();else text();
 float e=clamp((el-(1.25-F.y)/2.5*.42-R.x*.38)/1.55,0.,1.);e=e<.5?4.*e*e*e:1.-pow(2.-2.*e,3.)/2.;vec4 p=vec4(o,l);
 if(e<1.){float w=sin(e*PI),n=w*(V==3?.5:1.);p=mix(F,vec4(o,l),vec4(e,V==3?e*e:e,e,e));p.xyz+=n*vec3(.20*sin(p.y*3.1+t*.9)+.10*G.x,.20*cos(p.x*2.7-t*.8)+.10*G.y,.3*sin(fi));p.w+=w*.10;tn=mix(Ft,tn,e);}
 oP=p;oT=tn;float k=4.6/(4.6-p.z);vec2 d=p.xy*k*${f(ZOOM)}-mouse;float r=length(d);if(push>.02&&r<.34){float u=1.-r/.34;p.xy+=d*push*u*u*.42/(r+.05)+push*u*.05*G;p.w*=1.+u*.5;}
 gl_Position=vec4(p.xy*k*${f(ZOOM)}*fit,0,1);gl_PointSize=size*k*(.70+.75*R.z*R.z)*(1.+.7*smoothstep(.4,1.,p.w));v=vec4(mix(mix(mix(cA,cC,tn),mix(cB,cD,tn),e),vec3(1),.05+.6*smoothstep(.35,1.1,p.w)),p.w);}`;
const DOT=`#version 300 es
precision mediump float;in vec4 v;out vec4 c;void main(){vec2 d=gl_PointCoord*2.-1.;float r=dot(d,d);c=vec4(v.rgb*v.a*(exp(-r*6.5)+.16*max(0.,1.-r))*1.35,1);}`;
const FULL=`#version 300 es
void main(){gl_Position=vec4(gl_VertexID==1?3.:-1.,gl_VertexID==2?3.:-1.,0,1);}`,HEAD=`#version 300 es
precision highp float;uniform vec2 R;const vec2 AT=vec2(${f(HOLE.x)},${f(HOLE.y)});vec2 at(){return(gl_FragCoord.xy*2.-R)/min(R.x,R.y);}
`;
// 光線被重力彎曲後打在盤面的哪裡。只跟畫面大小有關，所以算一次就好
const BEND=HEAD+`layout(location=0)out vec4 a;layout(location=1)out vec4 b;
mat2 r2(float a){float c=cos(a),s=sin(a);return mat2(c,-s,s,c);}
void main(){vec2 u=(at()-AT)*r2(-${f(HOLE.r)});vec3 ro=vec3(0,0,46),rd=normalize(vec3(u*12.6,-46));ro.yz=ro.yz*r2(-${f(HOLE.t)});rd.yz=rd.yz*r2(-${f(HOLE.t)});
 vec3 p=ro+rd*27.,v=rd,cr=cross(p,v);float h2=dot(cr,cr);vec4 o[2];o[0]=o[1]=vec4(0);int n=0;
 for(int i=0;i<520;i++){float q2=dot(p,p),q=sqrt(q2);if(q<1.02||n>1||(q>19.&&dot(p,v)>0.))break;float d=clamp(q*.035,.02,.5);v+=-1.5*h2*p/(q2*q2*q)*d;vec3 w=p+v*d;
  if(p.y*w.y<0.){vec3 h=mix(p,w,p.y/(p.y-w.y));float r=length(h.xz);if(r>1.9&&r<15.){float be=min(.58,sqrt(.5/(r-1.)));vec3 vl=normalize(vec3(h.z,0,-h.x));o[n]=vec4(h.xz,sqrt(1.-be*be)/(1.-be*dot(vl,-normalize(v))),1);n++;}}p=w;}
 a=o[0];b=o[1];}`;
const DISK=HEAD+`uniform sampler2D A,B,Z;uniform float T;out vec4 f;
float ns(vec3 x){vec3 i=floor(x),f=fract(x);f=f*f*(3.-2.*f);vec2 c=textureLod(Z,(i.xy+vec2(37.,17.)*i.z+f.xy+.5)/256.,0.).rg;return mix(c.x,c.y,f.z);}
float ph(float r,float a,float t,float s){a+=t*2.6*pow(r,-1.5);float q=r+t*.10;vec2 d=vec2(cos(a),sin(a));return ns(vec3(d*r*.55,q*1.5+s))*.42+ns(vec3(d*r*1.4,q*4.6+s))*.35+ns(vec3(d*r*2.8,q*10.+s))*.23;}
vec4 dk(vec4 h){if(h.w<.5)return vec4(0);float r=length(h.xy),a=atan(h.y,h.x),P=9.,u=mod(T/P,64.),k=fract(u),m=abs(k*2.-1.),n=mix(ph(r,a,(k-.5)*P,floor(u)*7.),ph(r,a,(fract(u+.5)-.5)*P,mod(floor(u+.5),64.)*7.+31.),m);
 float x=clamp((r-2.3)/11.,0.,1.),d=pow(clamp(n*1.75,0.,1.6),mix(1.6,4.6,smoothstep(0.,.45,x)))*smoothstep(2.05,2.75,r)*smoothstep(13.2,6.,r);
 vec3 c=mix(vec3(1.,.74,.50),vec3(1.,.47,.18),smoothstep(0.,.32,x));c=mix(c,vec3(.80,.30,.10),smoothstep(.25,.9,x));return vec4(c*d*5.2*pow(2.7/r,2.15)*pow(h.z,2.3),clamp(d*1.25,0.,.93)*smoothstep(14.,9.,r));}
void main(){ivec2 p=ivec2(gl_FragCoord.xy);vec4 a=dk(texelFetch(A,p,0)),b=dk(texelFetch(B,p,0));vec2 q=at()-AT;float d=(length(q)-.2085)*min(R.x,R.y)*.5;vec3 c=vec3(1.,.80,.58)*exp(-d*d*.9)*(1.15-.75*q.x/.2085);
 f=vec4(min(a.rgb+(1.-a.a)*(b.rgb*1.1+(1.-b.a)*c*1.6),vec3(14)),1);}`;
const GLOW=HEAD+`uniform sampler2D A;uniform float K;out vec4 f;
vec3 bl(vec2 u,float l){vec2 e=exp2(l)/R*.8;vec3 s=textureLod(A,u,l).rgb*2.;for(int i=0;i<8;i++){float a=float(i)*.7854;s+=textureLod(A,u+vec2(cos(a),sin(a))*e,l).rgb;}return s*.1;}
void main(){vec2 u=gl_FragCoord.xy/R;vec3 c=textureLod(A,u,0.).rgb+bl(u,2.)*.16+bl(u,3.5)*.12+bl(u,5.)*.13*vec3(1.,.72,.5)+bl(u,6.3)*.17*vec3(1.,.58,.34)+bl(u,7.5)*.12*vec3(1.,.5,.28);
 vec2 q=at()-vec2(-.60,.44);float d=length(q),L=.021;vec3 pl=vec3(.012,.009,.008)+vec3(1.,.72,.5)*.55*pow(clamp(dot(q/L,normalize(vec2(.8,-.35))),0.,1.),5.)*smoothstep(.55,1.,d/L);
 c=mix(1.-exp(-c*1.15),pl,smoothstep(L,L-.006,d));c=pow(c,vec3(1.08))+(fract(sin(dot(gl_FragCoord.xy,vec2(12.99,78.23)))*43758.5)-.5)/220.;f=vec4(c*K,1);}`;

let cv,g,pts,disk,bend,glow,U,vaos,bufs,textBuf,bare,maps=[],hdr,noise,fboMap,fboHdr,mw=0,mh=0;            // 顯示卡上的東西
let view=GALAXY,shown=GALAXY,t=8,th=20,m0=0,el=0,K=0,flow=1,push=0,over=0,mouse=[9,9],cA,cB,cC,cD,blips=[],labels=[],num="",back=0; // 目前的畫面
let watcher=null,on=false,ready=false,last=0,wake=0,gaps=0,level=0,seen=true;

function program(vs,fs,capture){const p=g.createProgram();for(const[k,s]of[[g.VERTEX_SHADER,vs],[g.FRAGMENT_SHADER,fs]]){const h=g.createShader(k);g.shaderSource(h,s);g.compileShader(h);if(!g.getShaderParameter(h,g.COMPILE_STATUS)&&!g.isContextLost())throw Error(g.getShaderInfoLog(h));g.attachShader(p,h)}
 if(capture)g.transformFeedbackVaryings(p,capture,g.INTERLEAVED_ATTRIBS);g.linkProgram(p);if(!g.getProgramParameter(p,g.LINK_STATUS)&&!g.isContextLost())throw Error(g.getProgramInfoLog(p));
 const u={};for(let i=0,n=g.getProgramParameter(p,g.ACTIVE_UNIFORMS)||0;i<n;i++){const a=g.getActiveUniform(p,i).name;u[a.replace("[0]","")]=g.getUniformLocation(p,a)}return{p,u}}
const buffer=(data,use)=>{const b=g.createBuffer();g.bindBuffer(g.ARRAY_BUFFER,b);g.bufferData(g.ARRAY_BUFFER,data,use||g.STATIC_DRAW);return b};
function stars(){ // 每顆粒子的亂數和它在銀河裡的位置；之後都由顯示卡接手
 const a=new Float32Array(N*10);for(let i=0;i<N;i++){const u=random();let r,w,h,l,c;
  if(u<.17){r=Math.abs(gauss())*.17;w=random()*TAU;h=gauss()*.085*exp(-r*2);l=.16+.26*exp(-r*7);c=.95}
  else if(u<.8){const m=random()<.72,k=random()>.95,s=gauss()*(m?.17:.24);r=.13+1.22*pow(random(),.82);const q=s+gauss()*.05/r;w=(random()<.5?0:PI)+(m?0:PI*.52)-1.75*log(r/.13)+q;h=gauss()*.022;l=(m?.36:.24)*(1.15-.5*r)+(k?.6*random():0)+(Math.abs(q)<.07?.1:0);c=clamp(.62-r*.75+(k?.25:0))}
  else{r=.1+1.35*sqrt(random());w=random()*TAU;h=gauss()*.03;l=.17*(1.2-.6*r);c=.15}
  a.set([random(),random(),random(),gauss(),gauss(),r,w,h,l,c],i*10)}return a}
function setup(){
 g=cv.getContext("webgl2",{alpha:false,antialias:false,powerPreference:"low-power",failIfMajorPerformanceCaveat:true});if(!g)throw Error("no webgl2");
 pts=program(POINTS,DOT,["oP","oT"]);const fixed=buffer(stars()),far=new Float32Array(N*5);
 for(let i=0;i<N;i++){const a=random()*TAU,r=1.6+random();far.set([cos(a)*r,sin(a)*r,random()-.5,.1,.2],i*5)}   // 打開時從四面八方聚過來
 bufs=[buffer(far,g.DYNAMIC_COPY),buffer(far,g.DYNAMIC_COPY)];textBuf=buffer(new Float32Array(N*2),g.DYNAMIC_DRAW);
 vaos=bufs.map(b=>{const v=g.createVertexArray(),at=(i,n,s,o)=>{g.enableVertexAttribArray(i);g.vertexAttribPointer(i,n,g.FLOAT,false,s*4,o*4)};g.bindVertexArray(v);
  g.bindBuffer(g.ARRAY_BUFFER,fixed);at(0,3,10,0);at(1,2,10,3);at(2,3,10,5);at(3,2,10,8);g.bindBuffer(g.ARRAY_BUFFER,b);at(4,4,5,0);at(5,1,5,4);g.bindBuffer(g.ARRAY_BUFFER,textBuf);at(6,2,2,0);return v});
 bare=g.createVertexArray();g.bindVertexArray(null);g.bindBuffer(g.ARRAY_BUFFER,null);g.blendFunc(g.ONE,g.ONE);g.clearColor(0,0,0,1);mw=mh=0;maps=[];hdr=bend=null;
 if(g.getExtension("EXT_color_buffer_float")){bend=program(FULL,BEND);disk=program(FULL,DISK);glow=program(FULL,GLOW);fboMap=g.createFramebuffer();fboHdr=g.createFramebuffer();
  const a=new Uint8Array(131072);for(let i=0;i<65536;i++)a[i*2]=random()*256;for(let y=0;y<256;y++)for(let x=0;x<256;x++)a[(y*256+x)*2+1]=a[((y+17&255)*256+(x+37&255))*2];
  noise=g.createTexture();g.bindTexture(g.TEXTURE_2D,noise);g.texImage2D(g.TEXTURE_2D,0,g.RG8,256,256,0,g.RG,g.UNSIGNED_BYTE,a);g.texParameteri(g.TEXTURE_2D,g.TEXTURE_MIN_FILTER,g.LINEAR)}
 [cA,cC]=COLORS[shown];cB=cA;cD=cC;view=shown;m0=t;K=0;ready=true}
function texture(w,h,kind,mip){const x=g.createTexture();g.bindTexture(g.TEXTURE_2D,x);g.texStorage2D(g.TEXTURE_2D,mip?floor(Math.log2(max(w,h)))+1:1,kind,w,h);
 for(const[k,v]of[[g.TEXTURE_MIN_FILTER,mip?g.LINEAR_MIPMAP_LINEAR:g.NEAREST],[g.TEXTURE_MAG_FILTER,mip?g.LINEAR:g.NEAREST],[g.TEXTURE_WRAP_S,g.CLAMP_TO_EDGE],[g.TEXTURE_WRAP_T,g.CLAMP_TO_EDGE]])g.texParameteri(g.TEXTURE_2D,k,v);return x}
function drawHole(w,h){
 const pass=(p,to,tex)=>{g.bindFramebuffer(g.FRAMEBUFFER,to);g.useProgram(p.p);g.uniform2f(p.u.R,w,h);tex.forEach(([n,x],i)=>{g.activeTexture(g.TEXTURE0+i);g.bindTexture(g.TEXTURE_2D,x);g.uniform1i(p.u[n],i)})},tri=()=>g.drawArrays(g.TRIANGLES,0,3);
 g.disable(g.BLEND);g.bindVertexArray(bare);
 if(w!=mw||h!=mh){mw=w;mh=h;for(const x of[...maps,hdr])if(x)g.deleteTexture(x);maps=[0,1].map(()=>texture(w,h,g.RGBA32F));hdr=texture(w,h,g.RGBA16F,true);
  g.bindFramebuffer(g.FRAMEBUFFER,fboMap);maps.forEach((x,i)=>g.framebufferTexture2D(g.FRAMEBUFFER,g.COLOR_ATTACHMENT0+i,g.TEXTURE_2D,x,0));g.drawBuffers([g.COLOR_ATTACHMENT0,g.COLOR_ATTACHMENT1]);
  g.bindFramebuffer(g.FRAMEBUFFER,fboHdr);g.framebufferTexture2D(g.FRAMEBUFFER,g.COLOR_ATTACHMENT0,g.TEXTURE_2D,hdr,0);pass(bend,fboMap,[]);tri()}
 pass(disk,fboHdr,[["A",maps[0]],["B",maps[1]],["Z",noise]]);g.uniform1f(disk.u.T,th);tri();
 g.activeTexture(g.TEXTURE0);g.bindTexture(g.TEXTURE_2D,hdr);g.generateMipmap(g.TEXTURE_2D);pass(glow,null,[["A",hdr]]);g.uniform1f(glow.u.K,K);tri()}
function uniforms(w,h){
 const u=pts.u,m=min(w,h);g.useProgram(pts.p);g.uniform1i(u.V,view);for(const[k,v]of[["t",t%5200],["th",th%5200],["el",el],["size",m/112],["push",push]])g.uniform1f(u[k],v);
 g.uniform2f(u.fit,m/w,m/h);g.uniform2f(u.mouse,...mouse);for(const[k,c]of[["cA",cA],["cB",cB],["cC",cC],["cD",cD]])g.uniform3f(u[k],...c.map(v=>v/255));
 g.uniform1i(u.Bn,blips.length);if(blips.length)g.uniform4fv(u.B,blips.flatMap(b=>[b.x,b.y,b.r,b.k]))}
function frame(dt){
 t+=dt;th+=dt*flow;el=calm.matches?99:t-m0;push+=((over?1:0)-push)*min(1,dt*6);if(back&&t>back){back=0;morph(shown)}
 const r=level?1:min(2,max(1.5,devicePixelRatio||1)),w=Math.round(cv.clientWidth*r),h=Math.round(cv.clientHeight*r);if(!w||!h)return;
 if(cv.width!=w||cv.height!=h){cv.width=w;cv.height=h}g.viewport(0,0,w,h);g.clear(g.COLOR_BUFFER_BIT);
 const hole=view==BLACK&&bend&&!level;K=calm.matches?+!!hole:clamp(K+(hole?(el>1?dt/1.3:0):-dt/.7));if(K>.002&&bend&&!level)drawHole(w,h);
 g.enable(g.BLEND);g.bindVertexArray(vaos[0]);uniforms(w,h);g.drawArrays(g.POINTS,0,N);g.bindVertexArray(null);
 const see=view==WAVE?clamp((el-1.6)/.8):0;for(const{e,x,y,r,mid}of labels){if(!see){e.style.opacity=0;continue}
  const Y=y*cos(TILT)+.08*sin(TILT),Z=-y*sin(TILT)+.08*cos(TILT),k=4.6/(4.6-Z)*ZOOM/2*min(cv.clientWidth,cv.clientHeight),u=((t-r/SPD)%PER+PER)%PER;
  e.style.opacity=see*(mid?.8:.6+.4*exp(-u*.9));e.style.transform=`translate(${cv.clientWidth/2+x*k}px,${cv.clientHeight/2-Y*k+(mid?22:-30)}px) translate(-50%,-50%)`}}
// 換形狀：先請顯示卡把粒子「現在的位置」存進另一塊記憶體，再從那裡飛過去，所以變到一半再換也不會跳
function morph(to){
 const w=cv.width||1,h=cv.height||1,tf=g.createTransformFeedback();g.bindVertexArray(vaos[0]);uniforms(w,h);g.bindTransformFeedback(g.TRANSFORM_FEEDBACK,tf);g.bindBufferBase(g.TRANSFORM_FEEDBACK_BUFFER,0,bufs[1]);
 g.enable(g.RASTERIZER_DISCARD);g.beginTransformFeedback(g.POINTS);g.drawArrays(g.POINTS,0,N);g.endTransformFeedback();g.disable(g.RASTERIZER_DISCARD);
 g.bindBufferBase(g.TRANSFORM_FEEDBACK_BUFFER,0,null);g.bindTransformFeedback(g.TRANSFORM_FEEDBACK,null);g.deleteTransformFeedback(tf);g.bindVertexArray(null);vaos.reverse();bufs.reverse();
 const e=clamp(el/2),mix=(a,b)=>a.map((v,i)=>v+(b[i]-v)*e);cA=mix(cA,cB);cC=mix(cC,cD);[cB,cD]=COLORS[shown];view=to;m0=t;stir()}
function write(s){ // 把字畫在看不見的畫布上，取出每一點的位置給粒子排
 const c=document.createElement("canvas");c.width=560;c.height=200;const x=c.getContext("2d",{willReadFrequently:true});x.font="700 132px 'Segoe UI',sans-serif";x.textAlign="center";x.textBaseline="middle";x.fillText(s,280,104,540);
 const d=x.getImageData(0,0,560,200).data,p=[],a=new Float32Array(N*2);for(let i=0;i<200;i+=2)for(let j=0;j<560;j+=2)if(d[(i*560+j)*4+3]>120)p.push([(j-280)/235,(100-i)/235]);
 if(p.length)for(let i=0;i<N;i++)a.set(p[floor(i*p.length/11200)%p.length],i*2);g.bindBuffer(g.ARRAY_BUFFER,textBuf);g.bufferSubData(g.ARRAY_BUFFER,0,a);g.bindBuffer(g.ARRAY_BUFFER,null)}
// 什麼時候要畫：看得到，而且最近有在用。沒在用這個視窗就停在當下的畫面；用著但滑鼠沒動，1 分鐘後放慢、10 分鐘後停
let timer=0;
function stir(){wake=Date.now();if(on&&!timer){last=0;timer=requestAnimationFrame(tick)}}
function tick(ms){
 timer=0;if(!on||!ready||document.hidden||!seen)return;const idle=Date.now()-wake;
 if(calm.matches){frame(.03);return}
 if(el>DUR&&!back&&(idle>6e5||idle>6000&&!document.hasFocus()))return;
 timer=requestAnimationFrame(tick);const gap=ms-last;if(last&&gap<(idle>60000?78:30))return;
 const slow=last&&idle<60000&&gap>75&&gap<1000;gaps=clamp(gaps+(slow?1:-.5),0,45);if(gaps>=45){gaps=0;if(++level>1){on=false;dropped(false);return}} // 一直跑不順：先換簡單版，還是不行就不畫
 frame(min(.05,last?gap/1000:.03));last=ms}
let dropped=()=>{};
return{GALAXY,BLACK,WAVE,SAND,
 get on(){return on},
 start(box,fail){ // box：放畫布的元件；開不起來就呼叫 fail，畫面改用文字
  if(on)return;dropped=fail;cv=document.createElement("canvas");cv.setAttribute("aria-hidden","true");box.prepend(cv);
  try{setup()}catch(e){console.warn("cosmos:",e.message);ready=false;fail(false);return}
  on=true;level=gaps=0;cv.addEventListener("webglcontextlost",e=>{if(e.target===cv){on=ready=false;fail(true)}});   // 例如睡眠後顯示卡重置：下次更新再開
  box.onpointermove=e=>{const r=cv.getBoundingClientRect(),m=min(r.width,r.height);mouse=[((e.clientX-r.left)*2-r.width)/m,-((e.clientY-r.top)*2-r.height)/m];over=1;stir()};box.onpointerleave=()=>over=0;
  watcher=new IntersectionObserver(l=>{seen=l[l.length-1].isIntersecting;if(seen)stir()});watcher.observe(cv);stir()},
 stop(){if(!cv)return;on=ready=false;cancelAnimationFrame(timer);timer=0;if(watcher)watcher.disconnect();seen=true;for(const l of labels)l.e.remove();labels=[];const x=g&&g.getExtension("WEBGL_lose_context");cv.remove();if(x)x.loseContext();cv=g=null},
 set(state,speed,text){flow=clamp(speed,.4,3);num=text;if(!on)return;if(state!=shown){shown=state;back=0;morph(state)}},
 numbers(){if(!on||!num)return;if(view==TEXT){back=0;morph(shown)}else{write(num);morph(TEXT);back=t+5}},
 // 誰寫的：離中心越近、球越大，代表寫越多
 sources(box,rows){if(!on)return;for(const l of labels)l.e.remove();const top=rows.length?rows[0].bytes:1,A=[.2,2.2,5.35,4.1];
  blips=rows.slice(0,4).map((b,i)=>{const s=b.bytes/top,r=.40+.72*pow(1-s,.7)+(i?.05*i:0);return{x:cos(A[i])*min(r,1.12),y:sin(A[i])*min(r,1.12),r:min(r,1.12),k:.35+.65*s,name:b.name,size:b.size}});
  labels=[...blips,{x:0,y:0,r:0,mid:true,name:box.dataset.disk,size:""}].map(b=>{const e=document.createElement("span"),i=document.createElement("i"),m=document.createElement("em");i.textContent=b.name;m.textContent=b.size;e.append(i,m);box.append(e);return{...b,e}})},
 stir,frame}})();
for(const k of["focus","pointerdown","keydown"])addEventListener(k,Cosmos.stir);document.addEventListener("visibilitychange",Cosmos.stir);
