import test from "node:test";
import assert from "node:assert/strict";
import { createServer } from "vite";

const server = await createServer({configFile:false,server:{middlewareMode:true,hmr:false},optimizeDeps:{noDiscovery:true}});
const {realApi} = await server.ssrLoadModule("/src/services/real.ts");
const {publishable,optimize} = await server.ssrLoadModule("/src/services/workflow.ts");
await server.close();
const event = {eventId:"event",version:3};
const result = {source:"SOLVER",verification:"VERIFIED",status:"FEASIBLE",metrics:{hardViolations:0}};
const plan = {eventId:"event",eventVersion:3,planId:"new",result};
const job = {eventId:"event",eventVersion:3,jobId:"j",source:"SOLVER"};
const api = realApi("https://example.invalid/",async () => "synthetic");

function simulate(t,responses) {
  const calls = [];
  t.mock.method(globalThis,"fetch",async (path,init) => {
    assert.equal(init.headers.Authorization,"Bearer synthetic");
    calls.push([init.method,path.split(".invalid")[1],init.body && JSON.parse(init.body)]);
    const [value,status=200] = responses.shift();
    return Response.json(value,{status});
  });
  return calls;
}

test("repair submits once and polls to the matching plan",async t => {
  const calls = simulate(t,[[{...job,status:"QUEUED"},202],[{...job,status:"RUNNING"}],
    [{...job,status:"SUCCEEDED",planId:"new"}],[plan]]);
  const history = [];
  const value = await optimize(api,event,s=>history.push(s),{...plan,eventVersion:1,planId:"old"});
  assert.deepEqual(value,plan);
  assert.equal(history.length,3);
  assert.deepEqual(calls[0],["POST","/events/event/optimize",{eventVersion:3,mode:"REPAIR",previousPlanId:"old"}]);
  assert.deepEqual(calls.map(c=>c[1]),["/events/event/optimize","/jobs/j","/jobs/j","/plans/new"]);
});

test("service failure is never retried",async t => {
  const calls = simulate(t,[[{...job,status:"FAILED"}]]);
  await assert.rejects(optimize(api,event,()=>{}),/Service failure/);
  assert.equal(calls.length,1);
  assert.equal(calls[0][2].mode,"INITIAL");
});

test("only current real verified plans can publish",() => {
  assert.ok(publishable(plan,event,false));
  assert.ok(!publishable(plan,event,true));
  assert.ok(!publishable(plan,{...event,version:4},false));
  for(const patch of [{source:"MOCK"},{verification:"REJECTED"},{metrics:{hardViolations:1}},
    {status:"UNKNOWN"},{status:"INFEASIBLE"},{status:"MODEL_INVALID"}])
    assert.ok(!publishable({...plan,result:{...result,...patch}},event,false));
});

test("link, scoped seating, explanation and stale publish",async t => {
  const link = {attendeeSubject:"subject",guestId:"A"};
  const seat = {role:"ATTENDEE",eventId:"event",planId:"new",eventVersion:3,guestId:"A",tableId:"T1"};
  const calls = simulate(t,[[link],[seat],[{conclusion:"CAN_STAY"}],[{code:"VERSION_CONFLICT"},409]]);
  await api.linkAttendee("event",link);
  assert.deepEqual(await api.getSeating("event"),seat);
  assert.equal((await api.explain("new","A")).conclusion,"CAN_STAY");
  await assert.rejects(api.publishPlan("new",{eventVersion:3}),/409.*VERSION_CONFLICT/);
  assert.deepEqual(calls.map(c=>c[1]),["/events/event/attendee-links","/events/event/seating","/plans/new/move-explanation?guestId=A","/plans/new/publish"]);
});

test("Cognito redirect uses code and S256 PKCE at the registered callback",async t => {
  const values = new Map();
  const storage = {getItem:k=>values.get(k) ?? null,setItem:(k,v)=>values.set(k,v),
    removeItem:k=>values.delete(k),key:i=>[...values.keys()][i],get length(){return values.size;}};
  let redirect;
  const location = {origin:"http://localhost:5173",assign:url=>{redirect=new URL(url);}};
  for (const [name,value] of Object.entries({location,sessionStorage:storage,window:{self:{location},location,localStorage:storage,sessionStorage:storage,addEventListener(name,cb){if(name==="pageshow") queueMicrotask(cb)},removeEventListener(){}}})) {
    const old = Object.getOwnPropertyDescriptor(globalThis,name);
    Object.defineProperty(globalThis,name,{value,configurable:true});
    t.after(()=>{if(old) Object.defineProperty(globalThis,name,old); else delete globalThis[name];});
  }
  const vite = await createServer({configFile:false,envFile:false,server:{middlewareMode:true,hmr:false},
    optimizeDeps:{noDiscovery:true},}); Object.assign(vite.config.env,{
      VITE_COGNITO_ISSUER:"https://issuer.invalid",VITE_COGNITO_CLIENT_ID:"client",
      VITE_COGNITO_DOMAIN:"https://login.invalid",VITE_API_BASE_URL:"https://api.invalid"
    });
  try {
    const auth = await vite.ssrLoadModule("/src/services/auth.ts");
    await auth.signIn("event");
    assert.equal(redirect.origin,"https://login.invalid");
    assert.equal(redirect.pathname,"/oauth2/authorize");
    assert.equal(redirect.searchParams.get("response_type"),"code");
    assert.equal(redirect.searchParams.get("redirect_uri"),location.origin+"/auth/callback");
    assert.equal(redirect.searchParams.get("code_challenge_method"),"S256");
    assert.ok(redirect.searchParams.get("code_challenge"));
    assert.ok(redirect.searchParams.get("state"));
  } finally { await vite.close(); }
});
