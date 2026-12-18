import test from "node:test";
import assert from "node:assert/strict";
import {initial,submit,decide} from "./src/mocks/requests.ts";

test("a warmer table requires approval and a separate confirmation", () => {
  const pending = submit(initial,2,"Too cold");
  const r = pending.requests[0];
  assert.equal(submit(pending,1,"duplicate"),pending);
  assert.equal(decide(pending,r,"Moved"),pending);
  const approved = decide(pending,r,"Approved");
  assert.equal(approved.seat,0);
  assert.deepEqual(approved.counts,initial.counts);
  const moved = decide(approved,approved.requests[0],"Moved");
  assert.equal(moved.seat,2);
  assert.deepEqual(moved.counts,[7,7,8,6,6,8]);
  assert.equal(decide(moved,moved.requests[0],"Moved"),moved);
});

test("full tables and declined requests do not move guests", () => {
  assert.equal(submit(initial,5,"full"),initial);
  const pending = submit(initial,2,"Too cold");
  const declined = decide(pending,pending.requests[0],"Declined");
  assert.equal(declined.seat,0);
  assert.deepEqual(declined.counts,initial.counts);
  assert.equal(submit(declined,1,"Quiet").requests[0].status,"Pending");
});
