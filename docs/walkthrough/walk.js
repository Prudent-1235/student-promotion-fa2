// Usernames are made by the app from the last name (Niyonsaba -> niyonsaba, NIYONZIMA -> niyonzima).
// Drives the real app through the full workflow with the user's IT Level 5 modules and marks,
// taking a screenshot at each step. Every state change goes through the app's own pages and forms.
const fs = require("fs");
const puppeteer = require("puppeteer-core");
const chromium = require("@sparticuz/chromium");

const BASE = "http://127.0.0.1:8000";
const OUT = process.argv[2] || "/tmp/walk";
const STAFF_PW = process.env.STAFF_PW;            // local seed password, never printed
const START_PW = process.env.START_PW;            // DEFAULT_ACCOUNT_PASSWORD used by the running server
const NEW_PW = process.env.NEW_PW;          // the password each new account chooses at first sign-in
fs.mkdirSync(OUT, { recursive: true });

const MODULES = [
  ["ITL5101", "Programming Fundamentals", 15, 1, true, 34, 50],
  ["ITL5102", "Database Systems", 15, 1, true, 36, 50],
  ["ITL5103", "Computer Networks", 10, 1, false, 36, 56],
  ["ITL5104", "Discrete Mathematics", 10, 1, false, 37, 50],
  ["ITL5105", "Communication Skills", 10, 1, false, 31, 46],
  ["ITL5201", "Web Development", 15, 2, true, 35, 55],
  ["ITL5202", "Object-Oriented Programming", 15, 2, true, 35, 47],
  ["ITL5203", "Operating Systems", 10, 2, false, 36, 45],
  ["ITL5204", "Data Structures and Algorithms", 10, 2, false, 35, 52],
  ["ITL5205", "Entrepreneurship", 10, 2, false, 35, 54],
];
const LECT = { username: "niyonsaba", first: "Patrick", last: "Niyonsaba", email: "patrick.n@example.org" };
const STUDENT = { username: "niyonzima", first: "Jean Leandre", last: "NIYONZIMA", reg: "24RP00032" };

const sleep = ms => new Promise(r => setTimeout(r, ms));
let browser;

let page, current = null;
// The bundled Chromium runs in one process, so each user is a saved cookie jar on one page.
async function P(h) {
  if (current !== h) {
    if (current) current.cookies = await page.cookies();
    const old = await page.cookies(); if (old.length) await page.deleteCookie(...old);
    if (h.cookies && h.cookies.length) await page.setCookie(...h.cookies);
    current = h;
  }
  return page;
}
async function session(username, password) {
  const h = { username, cookies: [] };
  const pg = await P(h);
  await pg.goto(BASE + "/accounts/login/", { waitUntil: "networkidle0" });
  await pg.type("input[name=username]", username);
  await pg.type("input[name=password]", password);
  return h;
}
async function signIn(h) {
  const page = await P(h);
  await Promise.all([page.waitForNavigation({ waitUntil: "networkidle0" }), page.click("form[data-auth-form] button[type=submit]")]);
}
async function go(h, path) {
  const page = await P(h); await page.goto(BASE + path, { waitUntil: "networkidle0" }); await sleep(300); }
async function shot(h, name, full = false) {
  const page = await P(h);
  await sleep(500);
  await page.screenshot({ path: `${OUT}/${name}.png`, fullPage: full });
  console.log("shot", name, page.url().replace(BASE, ""));
}
async function selectByText(h, sel, text) {
  const page = await P(h);
  const v = await page.$eval(sel, (s, t) => { const o = [...s.options].find(o => o.textContent.trim().startsWith(t)); return o ? o.value : null; }, text);
  if (!v) throw new Error(`no option ${text} in ${sel}`);
  await page.select(sel, v);
}
async function setField(h, sel, value) {
  const page = await P(h);
  await page.$eval(sel, (el, v) => { el.value = ""; }, value);
  await page.type(sel, String(value));
}
async function submit(h, sel) {
  const page = await P(h);
  await Promise.all([page.waitForNavigation({ waitUntil: "networkidle0" }), page.click(sel)]);
  await sleep(300);
}
// Buttons with data-confirm open a SweetAlert dialog first.
async function submitConfirmed(h, sel, shotName) {
  const page = await P(h);
  await page.click(sel);
  await page.waitForSelector(".swal2-confirm", { visible: true });
  if (shotName) await shot(h, shotName);
  await Promise.all([page.waitForNavigation({ waitUntil: "networkidle0" }), page.click(".swal2-confirm")]);
  await sleep(300);
}
async function firstPassword(h, shotName) {
  const page = await P(h);
  await page.waitForSelector("#fp1", { visible: true });
  await shot(h, shotName);
  await page.type("#fp1", NEW_PW);
  await page.type("#fp2", NEW_PW);
  await submit(h, "form[action$='/password/first/'] button[type=submit]");
}

(async () => {
  browser = await puppeteer.launch({ args: chromium.args, executablePath: await chromium.executablePath(), headless: true });
  page = await browser.newPage();
  await page.setViewport({ width: 1600, height: 1000 });
  await page.emulateMediaFeatures([{ name: "prefers-reduced-motion", value: "reduce" }]);
  page.on("pageerror", e => console.log("PAGEERROR", e.message));

  // 1. Administrator signs in and creates the lecturer account (no password typed).
  const admin = await session("admin1", STAFF_PW);
  await shot(admin, "01_admin_sign_in");
  await signIn(admin);
  await go(admin, "/accounts/users/new/");
  await setField(admin, "#id_first_name", LECT.first);
  await setField(admin, "#id_last_name", LECT.last);
  await setField(admin, "#id_email", LECT.email);
  await (await P(admin)).select("#id_role", "LECTURER");
  await selectByText(admin, "#id_department", "Information and Communication");
  await shot(admin, "02_admin_create_lecturer");
  await submit(admin, "form[novalidate] button.btn-primary[type=submit]");
  await go(admin, "/accounts/users/");
  await shot(admin, "03_admin_users_list");

  // 2. Lecturer's first sign-in: the pop-up blocks the app until a new password is set.
  const lect = await session(LECT.username, START_PW);
  await signIn(lect);
  await firstPassword(lect, "04_lecturer_first_sign_in");

  // 3. HoD creates the ten IT Level 5 modules and assigns the lecturer.
  const hod = await session("hod_ict", STAFF_PW);
  await signIn(hod);
  for (const [i, [code, title, credits, sem, core]] of MODULES.entries()) {
    await go(hod, "/hod/modules/new/");
    await setField(hod, "#id_code", code);
    await setField(hod, "#id_title", title);
    await setField(hod, "#id_credits", credits);
    await (await P(hod)).select("#id_level", "5");
    await (await P(hod)).select("#id_semester", String(sem));
    await selectByText(hod, "#id_programme", "Information Technology");
    await selectByText(hod, "#id_lecturer", `${LECT.first} ${LECT.last}`);
    const comp = await (await P(hod)).$eval("#id_is_compulsory", e => e.checked); if (!comp) await (await P(hod)).click("#id_is_compulsory");
    const isCore = await (await P(hod)).$eval("#id_is_core", e => e.checked); if (isCore !== core) await (await P(hod)).click("#id_is_core");
    if (i === 0) await shot(hod, "05_hod_create_module");
    await submit(hod, "form[novalidate] button.btn-primary[type=submit]");
  }
  await go(hod, "/hod/modules/");
  await shot(hod, "06_hod_modules_list");

  // 4. Registrar creates the student record and login (no password typed).
  const reg = await session("registrar1", STAFF_PW);
  await signIn(reg);
  await go(reg, "/registrar/students/new/");
  await setField(reg, "#id_first_name", STUDENT.first);
  await setField(reg, "#id_last_name", STUDENT.last);
  await setField(reg, "#id_reg_number", STUDENT.reg);
  await selectByText(reg, "#id_programme", "Information Technology");
  await (await P(reg)).select("#id_level", "5");
  await shot(reg, "07_registrar_create_student");
  await submit(reg, "form[novalidate] button.btn-primary[type=submit]");
  const studentUrl = (await P(reg)).url().replace(BASE, "");
  await shot(reg, "08_registrar_student_not_scored", true);

  // 5. Student's first sign-in, then module registration.
  const stu = await session(STUDENT.username, START_PW);
  await signIn(stu);
  await firstPassword(stu, "09_student_first_sign_in");
  await go(stu, "/student/registration/");
  await shot(stu, "10_student_registration_open");
  for (let i = 0; i < MODULES.length; i++) {
    await submitConfirmed(stu, "form button[data-confirm]", i === 0 ? "11_student_register_confirm" : null);
  }
  await shot(stu, "12_student_registered", true);
  await go(stu, "/student/results/");
  await shot(stu, "13_student_results_waiting");

  // 6. Lecturer enters CAT and SA for each module, saves and submits.
  await go(lect, "/lecturer/modules/");
  await shot(lect, "14_lecturer_my_modules", true);
  const markLinks = await (await P(lect)).$$eval("a[href*='/marks/']", as => [...new Set(as.map(a => a.getAttribute("href")))]);
  const byCode = {};
  for (const href of markLinks) {
    await go(lect, href);
    const code = (await (await P(lect)).$eval("h1, .page-title, .topbar", e => e.textContent)).match(/ITL5\d{3}/)[0];
    byCode[code] = href;
  }
  for (const [code, , , , , cat, sa] of MODULES) {
    await go(lect, byCode[code]);
    await setField(lect, "input[name^=cat_]", cat);
    await setField(lect, "input[name^=sa_]", sa);
    if (code === "ITL5101") { await (await P(lect)).focus("input[name^=sa_]"); await shot(lect, "15_lecturer_enter_marks"); }
    await submit(lect, "button[name=action][value=save]");
    await submitConfirmed(lect, "button[name=action][value=submit]", code === "ITL5101" ? "16_lecturer_submit_confirm" : null);
    if (code === "ITL5101") await shot(lect, "17_lecturer_marks_submitted");
  }

  // 7. HoD reviews each mark sheet and forwards it.
  await go(hod, "/hod/reviews/");
  await shot(hod, "18_hod_reviews_list", true);
  const reviewLinks = await (await P(hod)).$$eval("a[href^='/hod/reviews/']", as => [...new Set(as.map(a => a.getAttribute("href")).filter(h => /\/\d+\/$/.test(h)))]);
  let first = true;
  for (const href of reviewLinks) {
    await go(hod, href);
    if (first) await shot(hod, "19_hod_review_detail");
    await submitConfirmed(hod, "button[name=action][value=forward]", first ? "20_hod_forward_confirm" : null);
    first = false;
  }

  // 8. Registrar sees forwarded marks, records the year record and runs the prediction.
  await go(reg, "/results/forwarded/");
  await shot(reg, "21_registrar_forwarded_marks");
  await go(reg, studentUrl);
  await setField(reg, "#id_attendance", 95);
  await setField(reg, "#id_previous_repeats", 0);
  await setField(reg, "#id_reassessment_modules", 0);
  await setField(reg, "#id_evidence_note", "Attendance register 2025/2026, semesters 1 and 2");
  await shot(reg, "22_registrar_year_record");
  await submit(reg, "form[novalidate] button.btn-primary[type=submit]");
  await shot(reg, "23_registrar_ready_to_predict", true);
  await submit(reg, "form[action*='/predictions/run/'] button");
  const predUrl = (await P(reg)).url().replace(BASE, "");
  await shot(reg, "24_prediction_result");

  // 9. Registrar confirms with evidence; the Administrator approves and publishes.
  await setField(reg, "textarea[name=note]", "Checked forwarded marks, credits and attendance register against the promotion regulations");
  await submitConfirmed(reg, "button[name=action][value=confirm]", "25_registrar_confirm");
  await shot(reg, "26_registrar_confirmed");
  await go(admin, "/predictions/");
  await shot(admin, "27_admin_approval_queue");
  await go(admin, predUrl);
  await setField(admin, "textarea[name=note]", "Approved by the academic board, meeting of 18 December 2026");
  await submitConfirmed(admin, "button[name=action][value=approve]", "28_admin_approve_confirm");
  await shot(admin, "29_admin_published");

  // 10. Student sees the official outcome.
  await go(stu, "/student/results/");
  await shot(stu, "30_student_published_result", true);
  await go(stu, "/");
  await shot(stu, "31_student_dashboard");

  // Extras for the explanation slides.
  await go(admin, "/predictions/model/");
  await shot(admin, "32_admin_model_health", true);
  await go(admin, "/predictions/rules/");
  await shot(admin, "33_admin_model_rules", true);
  await go(admin, "/accounts/audit/");
  await shot(admin, "34_admin_audit_log");

  fs.writeFileSync(`${OUT}/urls.json`, JSON.stringify({ studentUrl, predUrl }));
  await browser.close();
})().catch(async e => { console.error("FAILED", e); if (browser) await browser.close(); process.exit(1); });
