const reportRoot = "https://raw.githubusercontent.com/blackjack-and-hookers/Curbside-SF-Analysis/main/reports/latest/";
for (const chart of document.querySelectorAll("[data-chart]")) {
  chart.referrerPolicy = "no-referrer";
  chart.src = reportRoot + chart.dataset.chart + ".png";
}
for (const link of document.querySelectorAll("[data-csv]")) {
  link.href = reportRoot + link.dataset.csv + ".csv";
  link.setAttribute("aria-label", `Open ${link.dataset.csv.replaceAll("-", " ")} CSV`);
}
const summary = document.getElementById("analysis-summary");
fetch(reportRoot + "source.json", { credentials: "omit", cache: "no-cache", referrerPolicy: "no-referrer" })
  .then((response) => {
    if (!response.ok) throw new Error("Analysis unavailable");
    return response.json();
  })
  .then((report) => {
    const format = new Intl.DateTimeFormat("en-US", { month: "short", year: "numeric", timeZone: "UTC" });
    const first = format.format(new Date(report.start));
    const last = format.format(new Date(Date.parse(report.end_exclusive) - 86400000));
    summary.textContent = `${report.meter_citations.toLocaleString("en-US")} meter-related citations · ${first}–${last} · source revision ${report.revision.slice(0, 10)}`;
  })
  .catch(() => {
    summary.textContent = "The latest report summary is unavailable. Try again when connected.";
  });
