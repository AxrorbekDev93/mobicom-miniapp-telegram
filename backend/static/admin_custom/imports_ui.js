document.addEventListener("DOMContentLoaded", function () {
    function norm(text) {
        return (text || "").replace(/\s+/g, " ").trim().toLowerCase();
    }

    document.querySelectorAll("td, span, div").forEach((el) => {
        const txt = norm(el.textContent);
        if (txt === "success") {
            el.classList.add("mc-status", "mc-status-success");
        } else if (txt === "failed") {
            el.classList.add("mc-status", "mc-status-failed");
        } else if (txt === "pending") {
            el.classList.add("mc-status", "mc-status-pending");
        }
    });
});

(function () {
    function moveAllFunctionsAfterDashboard() {
        const drawer = document.getElementById("mobi-all-functions-drawer");
        if (!drawer) return;

        const links = Array.from(document.querySelectorAll("a"));
        const dashboard = links.find(a => (a.textContent || "").trim() === "Dashboard");
        if (!dashboard) return;

        const dashboardLi = dashboard.closest("li");
        if (!dashboardLi || !dashboardLi.parentElement) return;

        dashboardLi.insertAdjacentElement("afterend", drawer);
    }

    document.addEventListener("DOMContentLoaded", moveAllFunctionsAfterDashboard);
    setTimeout(moveAllFunctionsAfterDashboard, 500);
})();
