export const zones = ["Cool · Windows", "Quiet · Garden", "Warm · Interior"];
export const tables = [0,1,2,0,1,2].map((zone,index) => ({zone, name:"Table 0" + (index+1)}));
export const attendee = "Mira Rao";
export type Request = {
  guest: string;
  from: number;
  to: number;
  note: string;
  status: "Pending" | "Approved" | "Moved" | "Declined";
};
export type Demo = { counts:number[]; seat:number; requests:Request[] };
export const initial: Demo = {
  counts:[8,7,7,6,6,8], seat:0,
  requests:[{guest:"Dev Patel", from:5, to:1, note:"Could I sit farther from the speakers?", status:"Pending"}]
};

export function submit(state:Demo, to:number, note:string): Demo {
  if (!tables[to] || to === state.seat || state.counts[to] >= 8 ||
    state.requests.some(r => r.guest === attendee && active(r))) return state;
  return {...state, requests:[{guest:attendee, from:state.seat, to, note, status:"Pending"}, ...state.requests]};
}

export function active(r:Request) {
  return r.status === "Pending" || r.status === "Approved";
}

export function decide(state:Demo, request:Request, status: "Approved" | "Declined" | "Moved"):Demo {
  if (!state.requests.includes(request) || !active(request)) return state;
  const {from,to,guest} = request;
  if (status === "Moved" && request.status !== "Approved") return state;
  if (status !== "Declined" && (state.counts[to] >= 8 || state.counts[from] < 1)) return state;
  const counts = [...state.counts];
  let seat = state.seat;
  if (status === "Moved") {
    counts[from]--;
    counts[to]++;
    if (guest === attendee) seat = to;
  }
  return {counts,seat,requests:state.requests.map(r => r === request ? {...r,status} : r)};
}
