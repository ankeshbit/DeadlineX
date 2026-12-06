import http from "k6/http";
import { check, sleep } from "k6";
import { Counter } from "k6/metrics";

const context = JSON.parse(open("./.tmp-load-context.json"));
const BASE_URL = context.api_base_url || "http://127.0.0.1:8000";
const STUDENT_TOKENS = context.student_tokens || [];
const ADMIN_TOKEN = context.admin_token || "";
const OPP_IDS = context.opportunity_ids || [];
const SEARCH_TAG = context.tag || "LoadTestOpp";

const serverErrors = new Counter("http_5xx_errors");
const rateLimited = new Counter("http_429_rate_limited");

export const options = {
  scenarios: {
    beta_student_traffic: {
      executor: "constant-vus",
      vus: 25,
      duration: "30s",
    },
  },
  thresholds: {
    http_5xx_errors: ["count == 0"],
    http_req_duration: ["p(95)<750"],
  },
};

function recordStatus(res) {
  if (res.status >= 500) {
    serverErrors.add(1);
  }
  if (res.status === 429) {
    rateLimited.add(1);
  }
}

export default function () {
  const vuIndex = (__VU - 1) % STUDENT_TOKENS.length;
  const studentHeaders = {
    Authorization: `Bearer ${STUDENT_TOKENS[vuIndex]}`,
  };
  const oppId = OPP_IDS[(__VU + __ITER) % OPP_IDS.length];

  // Health and readiness probes
  const healthRes = http.get(`${BASE_URL}/healthz`, { tags: { endpoint: "healthz" } });
  recordStatus(healthRes);
  check(healthRes, { "healthz 200": (r) => r.status === 200 });

  const readyRes = http.get(`${BASE_URL}/readyz`, { tags: { endpoint: "readyz" } });
  recordStatus(readyRes);
  check(readyRes, { "readyz 200": (r) => r.status === 200 });

  // Student discovery feed + filtered search + opportunity detail
  const feedRes = http.get(`${BASE_URL}/v1/opportunities?limit=20`, {
    headers: studentHeaders,
    tags: { endpoint: "opportunities_feed" },
  });
  recordStatus(feedRes);
  check(feedRes, { "feed 200": (r) => r.status === 200 });

  const searchRes = http.get(`${BASE_URL}/v1/opportunities?q=${SEARCH_TAG}&work_mode=remote`, {
    headers: studentHeaders,
    tags: { endpoint: "opportunities_search" },
  });
  recordStatus(searchRes);
  check(searchRes, { "search 200": (r) => r.status === 200 });

  const detailRes = http.get(`${BASE_URL}/v1/opportunities/${oppId}`, {
    headers: studentHeaders,
    tags: { endpoint: "opportunity_detail" },
  });
  recordStatus(detailRes);
  check(detailRes, { "detail 200": (r) => r.status === 200 });

  // Student profile, saved bookmarks, and application tracker
  const profileRes = http.get(`${BASE_URL}/v1/me/profile`, {
    headers: studentHeaders,
    tags: { endpoint: "me_profile" },
  });
  recordStatus(profileRes);
  check(profileRes, { "profile 200": (r) => r.status === 200 });

  const savedRes = http.get(`${BASE_URL}/v1/me/saved-opportunities`, {
    headers: studentHeaders,
    tags: { endpoint: "me_saved" },
  });
  recordStatus(savedRes);
  check(savedRes, { "saved 200": (r) => r.status === 200 });

  const appsRes = http.get(`${BASE_URL}/v1/me/applications`, {
    headers: studentHeaders,
    tags: { endpoint: "me_applications" },
  });
  recordStatus(appsRes);
  check(appsRes, { "applications 200": (r) => r.status === 200 });

  // Periodic admin analytics overview sample (once every 5 iterations per VU)
  if (__ITER % 5 === 0 && ADMIN_TOKEN) {
    const adminRes = http.get(`${BASE_URL}/v1/admin/analytics/overview`, {
      headers: { Authorization: `Bearer ${ADMIN_TOKEN}` },
      tags: { endpoint: "admin_analytics" },
    });
    recordStatus(adminRes);
    check(adminRes, { "admin analytics 200": (r) => r.status === 200 });
  }

  // Think time keeps authenticated discovery traffic realistic (~90 discovery reqs/min/user < 120 limit)
  sleep(1.5);
}
