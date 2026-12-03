(function () {
  "use strict";

  const tabButtons = document.querySelectorAll(".tab-btn");
  const tabPanels = {
    leads: document.getElementById("tab-leads"),
    chats: document.getElementById("tab-chats"),
    automation: document.getElementById("tab-automation"),
  };

  const statTotalLeads = document.getElementById("stat-total-leads");
  const statNewLeads = document.getElementById("stat-new-leads");
  const statLeadsToday = document.getElementById("stat-leads-today");
  const statTotalChats = document.getElementById("stat-total-chats");

  const searchInput = document.getElementById("lead-search");
  const statusFilter = document.getElementById("lead-status-filter");
  const exportCsvBtn = document.getElementById("export-csv-btn");
  const refreshBtn = document.getElementById("refresh-dashboard");
  const feedbackBanner = document.getElementById("admin-feedback");

  const leadsTbody = document.getElementById("leads-tbody");
  const chatsTbody = document.getElementById("chats-tbody");
  const automationTbody = document.getElementById("automation-tbody");

  let searchTimer = null;

  function showFeedback(type, message) {
    if (!feedbackBanner) return;
    feedbackBanner.textContent = message;
    feedbackBanner.className = "alert " + (type === "success" ? "alert-success" : "alert-error");
  }

  function clearChildren(el) {
    while (el.firstChild) {
      el.removeChild(el.firstChild);
    }
  }

  function createCell(text, className) {
    const td = document.createElement("td");
    if (className) td.className = className;
    td.textContent = text == null ? "" : String(text);
    return td;
  }

  function createBadge(value) {
    const span = document.createElement("span");
    const normalized = String(value || "").toLowerCase();
    span.className = "badge badge-" + (normalized || "neutral");
    span.textContent = normalized || "unknown";
    return span;
  }

  async function apiFetch(url, options) {
    const response = await fetch(url, options);
    if (response.status === 401) {
      window.location.href = "/admin/login";
      throw new Error("Session expired");
    }
    if (!response.ok) {
      const payload = await response.json().catch(function () {
        return {};
      });
      throw new Error(payload.detail || "Request failed");
    }
    return response.json();
  }

  function updateExportLink() {
    if (!exportCsvBtn) return;
    const params = new URLSearchParams();
    const searchVal = searchInput ? searchInput.value.trim() : "";
    const statusVal = statusFilter ? statusFilter.value : "";
    if (searchVal) params.set("search", searchVal);
    if (statusVal) params.set("status_filter", statusVal);
    const qs = params.toString();
    exportCsvBtn.href = "/api/admin/leads/export" + (qs ? "?" + qs : "");
  }

  async function loadStats() {
    const stats = await apiFetch("/api/admin/stats");
    if (statTotalLeads) statTotalLeads.textContent = stats.total_leads;
    if (statNewLeads) statNewLeads.textContent = stats.new_leads;
    if (statLeadsToday) statLeadsToday.textContent = stats.leads_today;
    if (statTotalChats) statTotalChats.textContent = stats.total_chats;
  }

  async function loadLeads() {
    if (!leadsTbody) return;
    updateExportLink();
    const params = new URLSearchParams();
    if (searchInput && searchInput.value.trim()) {
      params.set("search", searchInput.value.trim());
    }
    if (statusFilter && statusFilter.value) {
      params.set("status_filter", statusFilter.value);
    }
    const qs = params.toString();
    const data = await apiFetch("/api/admin/leads" + (qs ? "?" + qs : ""));
    const leads = data.leads || [];

    clearChildren(leadsTbody);
    if (leads.length === 0) {
      const tr = document.createElement("tr");
      const td = createCell("No matching leads found.", "empty-cell");
      td.colSpan = 7;
      tr.appendChild(td);
      leadsTbody.appendChild(tr);
      return;
    }

    leads.forEach(function (lead) {
      const tr = document.createElement("tr");
      tr.appendChild(createCell("#" + lead.id));
      tr.appendChild(createCell(lead.name));

      const contactTd = document.createElement("td");
      const emailDiv = document.createElement("div");
      emailDiv.textContent = lead.email;
      const phoneDiv = document.createElement("div");
      phoneDiv.className = "cell-sub";
      phoneDiv.textContent = lead.phone;
      contactTd.appendChild(emailDiv);
      contactTd.appendChild(phoneDiv);
      tr.appendChild(contactTd);

      tr.appendChild(createCell(lead.interest));
      tr.appendChild(createCell(lead.message || "—", "cell-pre"));

      const statusTd = document.createElement("td");
      const select = document.createElement("select");
      select.className = "status-select";
      select.setAttribute("aria-label", "Status for lead " + lead.id);
      ["new", "contacted", "closed"].forEach(function (optValue) {
        const option = document.createElement("option");
        option.value = optValue;
        option.textContent = optValue.charAt(0).toUpperCase() + optValue.slice(1);
        if (lead.status === optValue) option.selected = true;
        select.appendChild(option);
      });
      select.addEventListener("change", async function () {
        const nextStatus = select.value;
        select.disabled = true;
        try {
          await apiFetch("/api/admin/leads/" + lead.id, {
            method: "PATCH",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ status: nextStatus }),
          });
          showFeedback("success", "Updated lead #" + lead.id + " status to " + nextStatus + ".");
          await loadStats();
        } catch (err) {
          showFeedback("error", err.message || "Failed to update lead status.");
          await loadLeads();
        } finally {
          select.disabled = false;
        }
      });
      statusTd.appendChild(select);
      tr.appendChild(statusTd);

      tr.appendChild(createCell(lead.created_at));
      leadsTbody.appendChild(tr);
    });
  }

  async function loadChats() {
    if (!chatsTbody) return;
    const data = await apiFetch("/api/admin/chats");
    const chats = data.chats || [];

    clearChildren(chatsTbody);
    if (chats.length === 0) {
      const tr = document.createElement("tr");
      const td = createCell("No chat logs recorded yet.", "empty-cell");
      td.colSpan = 6;
      tr.appendChild(td);
      chatsTbody.appendChild(tr);
      return;
    }

    chats.forEach(function (chat) {
      const tr = document.createElement("tr");
      tr.appendChild(createCell("#" + chat.id));
      tr.appendChild(createCell(String(chat.session_id).slice(0, 12) + "..."));
      tr.appendChild(createCell(chat.user_message, "cell-pre"));
      tr.appendChild(createCell(chat.bot_reply, "cell-pre"));

      const sourceTd = document.createElement("td");
      sourceTd.appendChild(createBadge(chat.source === "gemini" ? "success" : "new"));
      const sourceText = document.createElement("div");
      sourceText.className = "cell-sub";
      sourceText.textContent = chat.source;
      sourceTd.appendChild(sourceText);
      tr.appendChild(sourceTd);

      tr.appendChild(createCell(chat.created_at));
      chatsTbody.appendChild(tr);
    });
  }

  async function loadAutomationLogs() {
    if (!automationTbody) return;
    const data = await apiFetch("/api/admin/automation-logs");
    const logs = data.logs || [];

    clearChildren(automationTbody);
    if (logs.length === 0) {
      const tr = document.createElement("tr");
      const td = createCell("No automation logs recorded yet.", "empty-cell");
      td.colSpan = 6;
      tr.appendChild(td);
      automationTbody.appendChild(tr);
      return;
    }

    logs.forEach(function (entry) {
      const tr = document.createElement("tr");
      tr.appendChild(createCell("#" + entry.id));

      const leadLabel = entry.lead_name
        ? "#" + entry.lead_id + " (" + entry.lead_name + ")"
        : "#" + entry.lead_id;
      tr.appendChild(createCell(leadLabel));
      tr.appendChild(createCell(entry.step));

      const statusTd = document.createElement("td");
      statusTd.appendChild(createBadge(entry.status));
      tr.appendChild(statusTd);

      tr.appendChild(createCell(entry.detail, "cell-pre"));
      tr.appendChild(createCell(entry.created_at));
      automationTbody.appendChild(tr);
    });
  }

  async function refreshAll() {
    try {
      await Promise.all([loadStats(), loadLeads(), loadChats(), loadAutomationLogs()]);
    } catch (err) {
      showFeedback("error", err.message || "Unable to refresh dashboard data.");
    }
  }

  tabButtons.forEach(function (btn) {
    btn.addEventListener("click", function () {
      const target = btn.getAttribute("data-tab");
      tabButtons.forEach(function (other) {
        const isActive = other === btn;
        other.classList.toggle("active", isActive);
        other.setAttribute("aria-selected", String(isActive));
      });
      Object.keys(tabPanels).forEach(function (key) {
        if (tabPanels[key]) {
          tabPanels[key].classList.toggle("hidden", key !== target);
        }
      });
    });
  });

  if (searchInput) {
    searchInput.addEventListener("input", function () {
      window.clearTimeout(searchTimer);
      searchTimer = window.setTimeout(function () {
        loadLeads().catch(function (err) {
          showFeedback("error", err.message);
        });
      }, 250);
    });
  }

  if (statusFilter) {
    statusFilter.addEventListener("change", function () {
      loadLeads().catch(function (err) {
        showFeedback("error", err.message);
      });
    });
  }

  if (refreshBtn) {
    refreshBtn.addEventListener("click", refreshAll);
  }

  refreshAll();
})();
