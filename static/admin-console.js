(() => {
  "use strict";

  const elements = {
    open: document.getElementById("openAdmin"),
    modal: document.getElementById("adminModal"),
    close: document.getElementById("closeAdmin"),
    backdrop: document.getElementById("closeAdminBackdrop"),
    logout: document.getElementById("adminLogout"),
    loginView: document.getElementById("adminLoginView"),
    consoleView: document.getElementById("adminConsoleView"),
    password: document.getElementById("adminPassword"),
    loginButton: document.getElementById("adminLoginButton"),
    loginMessage: document.getElementById("adminLoginMessage"),
    mailTab: document.getElementById("adminMailTab"),
    keyTab: document.getElementById("adminKeyTab"),
    hmeTab: document.getElementById("adminHmeTab"),
    sessionNote: document.getElementById("adminSessionNote"),
    mailPanel: document.getElementById("adminMailPanel"),
    hmePanel: document.getElementById("adminHmePanel"),
    hmeProfiles: document.getElementById("adminHmeProfiles"),
    hmeProfileTitle: document.getElementById("adminHmeProfileTitle"),
    hmeProfileAccount: document.getElementById("adminHmeProfileAccount"),
    hmeStatus: document.getElementById("adminHmeStatus"),
    hmeCheck: document.getElementById("adminHmeCheck"),
    hmeMetrics: document.getElementById("adminHmeMetrics"),
    hmeForwardTo: document.getElementById("adminHmeForwardTo"),
    hmeAliasCount: document.getElementById("adminHmeAliasCount"),
    hmeSessionText: document.getElementById("adminHmeSessionText"),
    hmeImport: document.getElementById("adminHmeImport"),
    hmeSessionMessage: document.getElementById("adminHmeSessionMessage"),
    hmeLabel: document.getElementById("adminHmeLabel"),
    hmeNote: document.getElementById("adminHmeNote"),
    hmeCreate: document.getElementById("adminHmeCreate"),
    hmeOutput: document.getElementById("adminHmeOutput"),
    hmeCopy: document.getElementById("adminHmeCopy"),
    hmeCreateMessage: document.getElementById("adminHmeCreateMessage"),
    accountList: document.getElementById("adminAccountList"),
    allCount: document.getElementById("adminAllCount"),
    mailboxTitle: document.getElementById("adminMailboxTitle"),
    mailCount: document.getElementById("adminMailCount"),
    search: document.getElementById("adminMailSearch"),
    refresh: document.getElementById("adminMailRefresh"),
    mailItems: document.getElementById("adminMailItems"),
    prevPage: document.getElementById("adminPrevPage"),
    nextPage: document.getElementById("adminNextPage"),
    pageLabel: document.getElementById("adminPageLabel"),
    previewEmpty: document.getElementById("adminPreviewEmpty"),
    mailTitle: document.getElementById("adminMailTitle"),
    mailMeta: document.getElementById("adminMailMeta"),
    mailBody: document.getElementById("adminMailBody"),
    htmlPreview: document.getElementById("adminHtmlPreview"),
    textView: document.getElementById("adminTextView"),
    htmlView: document.getElementById("adminHtmlView"),
    translate: document.getElementById("adminTranslate"),
    copyCode: document.getElementById("adminCopyCode"),
    mailCredentials: document.getElementById("adminMailCredentials"),
    recipientMailbox: document.getElementById("adminRecipientMailbox"),
    copyRecipientMailbox: document.getElementById("adminCopyRecipientMailbox"),
    accessKey: document.getElementById("adminAccessKey"),
    accessKeyStatus: document.getElementById("adminAccessKeyStatus"),
    copyAccessKey: document.getElementById("adminCopyAccessKey"),
    mailbox: document.getElementById("adminMailbox"),
    generateKey: document.getElementById("generateKey"),
    resetKey: document.getElementById("resetKey"),
    output: document.getElementById("adminOutput"),
    copyOutput: document.getElementById("copyAdminOutput"),
    keyMessage: document.getElementById("adminMessage")
  };

  const state = {
    token: "",
    role: "",
    accounts: [],
    account: "all",
    page: 1,
    totalPages: 1,
    query: "",
    selectedKey: "",
    currentMail: null,
    currentView: "html",
    loadingList: false,
    loadingDetail: false,
    listRequestId: 0,
    detailRequestId: 0,
    keyBusy: false,
    mailLoaded: false,
    isTranslated: false,
    isTranslating: false,
    hmeProfiles: [],
    hmeProfile: "",
    hmeCheck: null,
    hmeLoaded: false,
    hmeBusy: false
  };

  let searchTimer = null;

  elements.open.addEventListener("click", openAdminPanel);
  elements.close.addEventListener("click", closeAdminPanel);
  elements.backdrop.addEventListener("click", closeAdminPanel);
  elements.logout.addEventListener("click", logoutAdmin);
  elements.loginButton.addEventListener("click", enterAdminMailbox);
  elements.password.addEventListener("keydown", (event) => {
    if (event.key === "Enter") enterAdminMailbox();
  });
  elements.mailTab.addEventListener("click", () => switchAdminTab("mail"));
  elements.keyTab.addEventListener("click", () => switchAdminTab("key"));
  elements.hmeTab.addEventListener("click", () => switchAdminTab("hme"));
  elements.hmeCheck.addEventListener("click", checkHmeSession);
  elements.hmeImport.addEventListener("click", importHmeSession);
  elements.hmeCreate.addEventListener("click", createHmeAlias);
  elements.hmeCopy.addEventListener("click", copyHmeOutput);
  elements.refresh.addEventListener("click", () => loadMailList(true));
  elements.prevPage.addEventListener("click", () => changePage(-1));
  elements.nextPage.addEventListener("click", () => changePage(1));
  elements.textView.addEventListener("click", () => setAdminMailView("text"));
  elements.htmlView.addEventListener("click", () => setAdminMailView("html"));
  elements.translate.addEventListener("click", translateAdminMail);
  elements.copyCode.addEventListener("click", copyAdminCode);
  elements.copyRecipientMailbox.addEventListener("click", () => copyAdminCredential(
    elements.copyRecipientMailbox,
    "邮箱 ID 已复制"
  ));
  elements.copyAccessKey.addEventListener("click", () => copyAdminCredential(
    elements.copyAccessKey,
    "查询 Key 已复制"
  ));
  elements.generateKey.addEventListener("click", () => submitAdminKey("generate"));
  elements.resetKey.addEventListener("click", () => submitAdminKey("reset"));
  elements.copyOutput.addEventListener("click", copyAdminOutput);
  elements.search.addEventListener("input", () => {
    clearTimeout(searchTimer);
    searchTimer = setTimeout(() => {
      state.query = elements.search.value.trim();
      state.page = 1;
      loadMailList(false);
    }, 320);
  });
  elements.modal.addEventListener("click", (event) => {
    const accountButton = event.target.closest("[data-account]");
    if (accountButton) selectAccount(accountButton.dataset.account || "all");
    const hmeProfileButton = event.target.closest("[data-hme-profile]");
    if (hmeProfileButton) selectHmeProfile(hmeProfileButton.dataset.hmeProfile || "");
  });
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && !elements.modal.hidden) closeAdminPanel();
  });

  function openAdminPanel() {
    elements.modal.hidden = false;
    document.body.classList.add("has-modal");
    elements.mailbox.value = parseMailboxOnly(document.getElementById("mailbox").value.trim()) || elements.mailbox.value;
    elements.output.value = "";
    showKeyLanding();
    setTimeout(() => (state.token ? elements.mailbox : elements.password).focus(), 0);
  }

  function closeAdminPanel() {
    elements.modal.hidden = true;
    document.body.classList.remove("has-modal");
    elements.password.value = "";
  }

  async function ensureAdminSession() {
    if (state.token) return true;

    const password = elements.password.value.trim();
    if (!password) {
      elements.loginMessage.textContent = "请输入管理员密码。";
      elements.password.focus();
      return false;
    }

    setLoginBusy(true);
    elements.loginMessage.textContent = "正在验证身份并建立安全会话...";
    try {
      const response = await fetch("/api/admin/login", {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify({password})
      });
      const payload = await readJsonResponse(response, "管理员登录失败");
      if (!payload.ok) throw new Error(payload.message || "管理员登录失败");

      state.token = payload.token || "";
      state.role = payload.role || "";
      state.accounts = Array.isArray(payload.accounts) ? payload.accounts : [];
      state.account = "all";
      state.page = 1;
      state.query = "";
      elements.password.value = "";
      elements.search.value = "";
      renderAccountButtons();
      updateLandingAuthState();
      return true;
    } catch (error) {
      elements.loginMessage.textContent = error.message || "管理员登录失败";
      return false;
    } finally {
      setLoginBusy(false);
    }
  }

  async function enterAdminMailbox() {
    if (!await ensureAdminSession()) return;
    if (!canReadAdminMail()) {
      showKeyLanding();
      elements.loginMessage.textContent = "当前密码仅有 Key 管理权限，不能查看全部邮件。";
      elements.mailbox.focus();
      return;
    }
    showConsole();
    switchAdminTab("mail");
    await loadMailList(!state.mailLoaded);
  }

  async function logoutAdmin() {
    const token = state.token;
    clearAdminSession();
    if (token) {
      try {
        await fetch("/api/admin/logout", {
          method: "POST",
          headers: {"Authorization": `Bearer ${token}`}
        });
      } catch (error) {
        // 本地状态已经清除；网络异常时服务端会话将在服务重启时失效。
      }
    }
    showKeyLanding();
    elements.loginMessage.textContent = "已退出管理员会话。";
    elements.password.focus();
  }

  function showKeyLanding() {
    elements.loginView.hidden = false;
    elements.consoleView.hidden = true;
    updateLandingAuthState();
  }

  function showConsole() {
    if (!canReadAdminMail()) {
      showKeyLanding();
      return;
    }
    elements.loginView.hidden = true;
    elements.consoleView.hidden = false;
    elements.logout.hidden = false;
  }

  function setLoginBusy(isBusy) {
    const keyManagerOnly = Boolean(state.token) && !canReadAdminMail();
    elements.loginButton.disabled = isBusy || keyManagerOnly;
    elements.password.disabled = isBusy || Boolean(state.token);
    elements.loginButton.textContent = isBusy
      ? "验证中..."
      : keyManagerOnly
        ? "仅限 Key 管理"
        : "进入全部邮件";
  }

  function updateLandingAuthState() {
    const isAuthenticated = Boolean(state.token);
    elements.logout.hidden = !isAuthenticated;
    elements.password.disabled = isAuthenticated;
    elements.password.placeholder = isAuthenticated ? "管理员身份已验证" : "输入管理员密码";
    if (isAuthenticated && canReadAdminMail()) {
      elements.loginMessage.textContent = "管理员身份已验证，可管理 Key 或进入全部邮件。";
    } else if (isAuthenticated) {
      elements.loginMessage.textContent = "Key 管理身份已验证，仅可生成或重置 Key。";
    }
    setLoginBusy(false);
  }

  function canReadAdminMail() {
    return state.role === "full";
  }

  function switchAdminTab(tab) {
    if (tab === "key") {
      showKeyLanding();
      elements.mailbox.value = parseMailboxOnly(document.getElementById("mailbox").value.trim()) || elements.mailbox.value;
      setTimeout(() => elements.mailbox.focus(), 0);
      return;
    }
    if (!canReadAdminMail()) {
      showKeyLanding();
      elements.loginMessage.textContent = tab === "hme"
        ? "当前密码仅有 Key 管理权限，不能创建隐私邮箱。"
        : "当前密码仅有 Key 管理权限，不能查看全部邮件。";
      return;
    }
    const showHme = tab === "hme";
    elements.mailTab.classList.toggle("is-active", !showHme);
    elements.hmeTab.classList.toggle("is-active", showHme);
    elements.keyTab.classList.remove("is-active");
    elements.mailPanel.hidden = showHme;
    elements.hmePanel.hidden = !showHme;
    if (showHme && !state.hmeLoaded) loadHmeStatuses();
  }

  function renderAccountButtons() {
    elements.accountList.replaceChildren();
    state.accounts.forEach((account, index) => {
      const button = document.createElement("button");
      button.type = "button";
      button.className = "admin-account-item";
      button.dataset.account = account;

      const label = document.createElement("span");
      label.textContent = account;
      const count = document.createElement("strong");
      count.id = `adminAccountCount${index}`;
      count.dataset.accountCount = account;
      count.textContent = "—";
      button.append(label, count);
      elements.accountList.appendChild(button);
    });
    updateActiveAccount();
  }

  function selectAccount(account) {
    if (account !== "all" && !state.accounts.includes(account)) return;
    state.account = account;
    state.page = 1;
    state.selectedKey = "";
    updateActiveAccount();
    loadMailList(false);
  }

  function updateActiveAccount() {
    elements.modal.querySelectorAll("[data-account]").forEach((button) => {
      button.classList.toggle("is-active", button.dataset.account === state.account);
    });
    elements.mailboxTitle.textContent = state.account === "all" ? "全部邮件" : state.account;
  }

  async function loadMailList(forceRefresh) {
    if (!state.token || !canReadAdminMail()) return;
    const requestId = ++state.listRequestId;
    state.detailRequestId += 1;
    state.loadingList = true;
    state.loadingDetail = false;
    elements.refresh.disabled = true;
    elements.refresh.textContent = forceRefresh ? "刷新中..." : "载入中...";
    elements.mailItems.innerHTML = '<p class="admin-empty-state is-loading">正在读取邮件索引...</p>';

    try {
      const payload = await adminRequest("/api/admin/mails", {
        account: state.account,
        query: state.query,
        page: state.page,
        page_size: 40,
        refresh: Boolean(forceRefresh)
      }, "邮件列表读取失败");
      if (requestId !== state.listRequestId) return;

      state.page = payload.page || 1;
      state.totalPages = payload.total_pages || 1;
      state.mailLoaded = true;
      updateAccountCounts(payload.account_counts || {});
      renderMailList(payload.mails || []);
      elements.mailCount.textContent = state.query
        ? `找到 ${payload.total || 0} 封匹配邮件`
        : `共 ${payload.total || 0} 封邮件`;
      updatePagination();

      const mails = payload.mails || [];
      if (mails.length) {
        const selected = mails.find((mail) => mailKey(mail) === state.selectedKey) || mails[0];
        await loadMailDetail(selected);
      } else {
        clearAdminPreview("没有符合条件的邮件。", "尝试切换账号、清除搜索或刷新邮件索引。");
      }
    } catch (error) {
      if (requestId !== state.listRequestId) return;
      elements.mailItems.innerHTML = `<p class="admin-empty-state is-error">${escapeHtml(error.message || "邮件列表读取失败")}</p>`;
      elements.mailCount.textContent = "读取失败";
      clearAdminPreview("无法载入邮件", error.message || "请稍后重试。");
    } finally {
      if (requestId === state.listRequestId) {
        state.loadingList = false;
        elements.refresh.disabled = false;
        elements.refresh.textContent = "刷新";
      }
    }
  }

  function renderMailList(mails) {
    elements.mailItems.replaceChildren();
    if (!mails.length) {
      elements.mailItems.innerHTML = '<p class="admin-empty-state">暂无邮件</p>';
      return;
    }

    mails.forEach((mail) => {
      const button = document.createElement("button");
      button.type = "button";
      button.className = "admin-mail-row";
      button.dataset.mailKey = mailKey(mail);
      button.classList.toggle("is-active", mailKey(mail) === state.selectedKey);

      const avatar = document.createElement("span");
      avatar.className = "admin-sender-avatar";
      avatar.textContent = senderInitial(mail.sender);

      const content = document.createElement("span");
      content.className = "admin-mail-row-content";
      const top = document.createElement("span");
      top.className = "admin-mail-row-top";
      const sender = document.createElement("strong");
      sender.textContent = senderName(mail.sender);
      const date = document.createElement("time");
      date.textContent = compactDate(mail.date);
      top.append(sender, date);
      const subject = document.createElement("span");
      subject.className = "admin-mail-subject";
      subject.textContent = mail.subject || "无主题";
      const meta = document.createElement("span");
      meta.className = "admin-mail-row-meta";
      meta.textContent = `${mail.account} · ${mail.recipients || "未显示收件人"}`;
      content.append(top, subject, meta);

      if (mail.unread) {
        const unread = document.createElement("span");
        unread.className = "admin-unread-dot";
        unread.setAttribute("aria-label", "未读邮件");
        button.append(unread);
      }
      button.append(avatar, content);
      button.addEventListener("click", () => loadMailDetail(mail));
      elements.mailItems.appendChild(button);
    });
  }

  async function loadMailDetail(summary) {
    if (!summary) return;
    const requestId = ++state.detailRequestId;
    state.loadingDetail = true;
    state.selectedKey = mailKey(summary);
    markActiveMail();
    showPreviewLoading(summary.subject || "正在读取邮件");

    try {
      const payload = await adminRequest("/api/admin/mail", {
        account: summary.account,
        uid: summary.uid
      }, "邮件正文读取失败");
      if (requestId !== state.detailRequestId) return;
      state.currentMail = payload.mail || null;
      state.currentView = state.currentMail && state.currentMail.html_body ? "html" : "text";
      state.isTranslated = false;
      state.isTranslating = false;
      renderAdminMailDetail();
    } catch (error) {
      if (requestId !== state.detailRequestId) return;
      clearAdminPreview("邮件正文读取失败", error.message || "请稍后重试。", false);
    } finally {
      if (requestId === state.detailRequestId) state.loadingDetail = false;
    }
  }

  function renderAdminMailDetail() {
    const mail = state.currentMail;
    if (!mail) {
      clearAdminPreview("选择一封邮件", "邮件正文会显示在这里。");
      return;
    }

    const hasHtml = Boolean(mail.html_body);
    if (state.currentView === "html" && !hasHtml) state.currentView = "text";
    const translatedTitle = mail.translated_subject || mail.subject || "无主题";
    const translatedBody = mail.translated_body || mail.body || "";
    const htmlMode = state.currentView === "html" && hasHtml;
    elements.previewEmpty.hidden = true;
    elements.mailTitle.textContent = state.isTranslated ? translatedTitle : (mail.subject || "无主题");
    elements.mailMeta.textContent = [
      mail.account,
      mail.sender,
      mail.date,
      htmlMode ? (state.isTranslated ? "HTML 中文翻译" : "HTML 原文") : (state.isTranslated ? "中文翻译" : "文本原文")
    ].filter(Boolean).join(" · ");
    elements.textView.disabled = false;
    elements.htmlView.disabled = !hasHtml;
    elements.textView.classList.toggle("is-active", state.currentView === "text");
    elements.htmlView.classList.toggle("is-active", state.currentView === "html");
    renderAdminCredentials(mail);
    updateAdminTranslateButton();

    const code = mail.verification_code || "";
    elements.copyCode.disabled = !code;
    elements.copyCode.dataset.code = code;
    elements.copyCode.textContent = code || "无验证码";

    elements.mailBody.hidden = htmlMode;
    elements.htmlPreview.hidden = !htmlMode;
    if (htmlMode) {
      elements.mailBody.textContent = "";
      elements.htmlPreview.srcdoc = buildHtmlPreview(mail, state.isTranslated);
    } else {
      elements.htmlPreview.srcdoc = "";
      elements.mailBody.textContent = state.isTranslated
        ? translatedBody
        : (mail.body || "（邮件没有可显示的文本正文）");
    }
  }

  function setAdminMailView(view) {
    if (!state.currentMail || (view === "html" && !state.currentMail.html_body)) return;
    if (state.currentView !== view) state.isTranslated = false;
    state.currentView = view;
    renderAdminMailDetail();
  }

  function showPreviewLoading(subject) {
    state.currentMail = null;
    elements.mailTitle.textContent = subject;
    elements.mailMeta.textContent = "正在读取完整正文...";
    elements.previewEmpty.hidden = false;
    elements.previewEmpty.querySelector("strong").textContent = "载入邮件";
    elements.previewEmpty.querySelector("span").textContent = "正在从 iCloud 读取完整正文。";
    elements.mailBody.hidden = true;
    elements.htmlPreview.hidden = true;
    elements.htmlPreview.srcdoc = "";
    elements.mailCredentials.hidden = true;
    elements.textView.disabled = true;
    elements.htmlView.disabled = true;
    elements.translate.disabled = true;
    elements.translate.textContent = "翻译";
    elements.copyCode.disabled = true;
    elements.copyCode.textContent = "无验证码";
    state.isTranslated = false;
    state.isTranslating = false;
  }

  function clearAdminPreview(title, message, resetSelection = true) {
    if (resetSelection) state.selectedKey = "";
    state.currentMail = null;
    elements.mailTitle.textContent = title;
    elements.mailMeta.textContent = message;
    elements.previewEmpty.hidden = false;
    elements.previewEmpty.querySelector("strong").textContent = title;
    elements.previewEmpty.querySelector("span").textContent = message;
    elements.mailBody.hidden = true;
    elements.mailBody.textContent = "";
    elements.htmlPreview.hidden = true;
    elements.htmlPreview.srcdoc = "";
    elements.mailCredentials.hidden = true;
    elements.textView.disabled = true;
    elements.htmlView.disabled = true;
    elements.translate.disabled = true;
    elements.translate.textContent = "翻译";
    elements.copyCode.disabled = true;
    elements.copyCode.dataset.code = "";
    elements.copyCode.textContent = "无验证码";
    state.isTranslated = false;
    state.isTranslating = false;
    markActiveMail();
  }

  function markActiveMail() {
    elements.mailItems.querySelectorAll(".admin-mail-row").forEach((row) => {
      row.classList.toggle("is-active", row.dataset.mailKey === state.selectedKey);
    });
  }

  async function copyAdminCode() {
    const code = elements.copyCode.dataset.code || "";
    if (!code) return;
    try {
      await writeClipboardText(code);
      elements.copyCode.textContent = "已复制";
      setTimeout(() => {
        if (elements.copyCode.dataset.code === code) elements.copyCode.textContent = code;
      }, 1400);
    } catch (error) {
      elements.copyCode.textContent = "复制失败";
    }
  }

  function renderAdminCredentials(mail) {
    const mailbox = String(mail.recipient_mailbox || "").trim();
    const accessKey = String(mail.access_key || "").trim();
    const keyHint = String(mail.key_hint || "").trim();
    elements.mailCredentials.hidden = false;

    elements.recipientMailbox.textContent = mailbox || "未识别";
    elements.copyRecipientMailbox.dataset.value = mailbox;
    elements.copyRecipientMailbox.disabled = !mailbox;
    elements.copyRecipientMailbox.title = mailbox || "未能从邮件头识别收件邮箱 ID";

    elements.copyAccessKey.dataset.value = accessKey;
    elements.copyAccessKey.disabled = !accessKey;
    if (accessKey) {
      elements.accessKey.textContent = accessKey;
      elements.accessKeyStatus.textContent = mail.key_enabled === false ? "已停用 · 复制" : "复制";
      elements.copyAccessKey.title = "复制查询 Key";
    } else if (mail.key_status === "hash_only") {
      elements.accessKey.textContent = keyHint ? `原 Key 尾号 ${keyHint}` : "原 Key 仅保存哈希";
      elements.accessKeyStatus.textContent = "重置后可查看";
      elements.copyAccessKey.title = "旧 Key 仅保存不可逆哈希，不能还原；重置后新 Key 可再次查看";
    } else {
      elements.accessKey.textContent = "未绑定 Key";
      elements.accessKeyStatus.textContent = "不可复制";
      elements.copyAccessKey.title = "该邮箱尚未绑定查询 Key";
    }
  }

  async function copyAdminCredential(button, successMessage) {
    const value = button.dataset.value || "";
    if (!value) return;
    const status = button.querySelector("small");
    const previous = status ? status.textContent : "";
    try {
      await writeClipboardText(value);
      if (status) status.textContent = "已复制";
      setAdminNotice(successMessage);
      setTimeout(() => {
        if (button.dataset.value === value && status) status.textContent = previous;
      }, 1400);
    } catch (error) {
      selectAdminCredentialText(button);
      if (status) status.textContent = "已选中";
      setAdminNotice("浏览器限制自动复制，内容已选中，可按 Ctrl+C。", false);
    }
  }

  function selectAdminCredentialText(button) {
    const code = button.querySelector("code");
    if (!code || !window.getSelection) return;
    const range = document.createRange();
    range.selectNodeContents(code);
    const selection = window.getSelection();
    selection.removeAllRanges();
    selection.addRange(range);
  }

  async function translateAdminMail() {
    const mail = state.currentMail;
    if (!mail || state.isTranslating) return;

    if (state.isTranslated) {
      state.isTranslated = false;
      renderAdminMailDetail();
      setAdminNotice("已切回邮件原文");
      return;
    }

    if (state.currentView === "html") {
      await translateAdminHtmlMail(mail);
      return;
    }

    if (mail.translated_body || mail.translated_subject) {
      state.isTranslated = true;
      renderAdminMailDetail();
      setAdminNotice("已显示中文翻译");
      return;
    }

    state.isTranslating = true;
    updateAdminTranslateButton();
    setAdminNotice("正在翻译文本邮件...");
    try {
      const response = await fetch("/api/translate", {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify({
          subject: mail.subject || "",
          body: mail.body || ""
        })
      });
      const payload = await readJsonResponse(response, "翻译失败");
      if (!payload.ok) throw new Error(payload.message || "翻译失败");
      mail.translated_subject = payload.subject || mail.subject || "";
      mail.translated_body = payload.body || mail.body || "";
      state.isTranslated = true;
      renderAdminMailDetail();
      setAdminNotice("已翻译为中文");
    } catch (error) {
      setAdminNotice(error.message || "翻译失败", true);
    } finally {
      state.isTranslating = false;
      updateAdminTranslateButton();
    }
  }

  async function translateAdminHtmlMail(mail) {
    if (mail.translated_html_body) {
      state.isTranslated = true;
      renderAdminMailDetail();
      setAdminNotice("已显示 HTML 中文翻译");
      return;
    }

    const parsed = extractHtmlTextNodes(mail.html_body || "");
    if (!parsed.texts.length) {
      setAdminNotice("HTML 原文里没有可翻译文本", true);
      return;
    }

    state.isTranslating = true;
    updateAdminTranslateButton();
    setAdminNotice("正在翻译 HTML 原文...");
    try {
      const [titlePayload, textResponse] = await Promise.all([
        translateSubject(mail.subject || ""),
        fetch("/api/translate-texts", {
          method: "POST",
          headers: {"Content-Type": "application/json"},
          body: JSON.stringify({texts: parsed.texts})
        })
      ]);
      const textPayload = await readJsonResponse(textResponse, "HTML 翻译失败");
      if (!titlePayload.ok) throw new Error(titlePayload.message || "标题翻译失败");
      if (!textPayload.ok) throw new Error(textPayload.message || "HTML 翻译失败");

      mail.translated_subject = titlePayload.subject || mail.subject || "";
      mail.translated_html_body = applyHtmlTextTranslations(parsed.document, parsed.nodes, textPayload.texts || []);
      state.isTranslated = true;
      renderAdminMailDetail();
      setAdminNotice("已翻译 HTML 原文");
    } catch (error) {
      setAdminNotice(error.message || "HTML 翻译失败", true);
    } finally {
      state.isTranslating = false;
      updateAdminTranslateButton();
    }
  }

  function updateAdminTranslateButton() {
    const mail = state.currentMail;
    elements.translate.disabled = !mail || state.isTranslating || (state.currentView === "html" && !mail.html_body);
    elements.translate.textContent = state.isTranslating ? "翻译中..." : (state.isTranslated ? "原文" : "翻译");
    elements.translate.classList.toggle("is-original", state.isTranslated);
  }

  function setAdminNotice(message, isError = false) {
    elements.sessionNote.textContent = message;
    elements.sessionNote.classList.toggle("is-error", isError);
  }

  function updateAccountCounts(counts) {
    let total = 0;
    state.accounts.forEach((account) => {
      const count = Number(counts[account] || 0);
      total += count;
      const node = elements.accountList.querySelector(`[data-account-count="${CSS.escape(account)}"]`);
      if (node) node.textContent = String(count);
    });
    elements.allCount.textContent = String(total);
  }

  function updatePagination() {
    elements.pageLabel.textContent = `第 ${state.page} / ${state.totalPages} 页`;
    elements.prevPage.disabled = state.page <= 1;
    elements.nextPage.disabled = state.page >= state.totalPages;
  }

  function changePage(offset) {
    const next = state.page + offset;
    if (next < 1 || next > state.totalPages) return;
    state.page = next;
    state.selectedKey = "";
    loadMailList(false);
  }

  async function submitAdminKey(action) {
    if (state.keyBusy) return;
    const mailbox = parseMailboxOnly(elements.mailbox.value.trim());
    if (!mailbox || !mailbox.includes("@")) {
      elements.keyMessage.textContent = "请输入完整的隐私邮箱地址。";
      elements.mailbox.focus();
      return;
    }

    if (!await ensureAdminSession()) {
      elements.keyMessage.textContent = "管理员身份验证失败，Key 未修改。";
      return;
    }

    setKeyBusy(true);
    elements.keyMessage.textContent = action === "reset" ? "正在重置 Key..." : "正在生成 Key...";
    elements.output.value = "";
    try {
      const payload = await adminRequest("/api/admin/mailbox-key", {
        admin_password: "",
        mailbox,
        action
      }, "Key 操作失败");
      elements.mailbox.value = payload.mailbox || mailbox;
      elements.output.value = payload.credential || "";
      elements.keyMessage.textContent = payload.message || "操作完成。";
      setStatus(action === "reset" ? "Key 已重置" : "Key 已生成");
    } catch (error) {
      elements.keyMessage.textContent = error.message || "Key 操作失败";
    } finally {
      setKeyBusy(false);
    }
  }

  async function loadHmeStatuses() {
    if (state.hmeBusy) return;
    setHmeBusy(true);
    elements.hmeSessionMessage.textContent = "正在读取两个账号的会话状态...";
    try {
      const payload = await adminRequest("/api/admin/hme/status", {}, "读取 HME 会话状态失败");
      state.hmeProfiles = Array.isArray(payload.profiles) ? payload.profiles : [];
      state.hmeLoaded = true;
      if (!state.hmeProfiles.some((profile) => profile.id === state.hmeProfile)) {
        state.hmeProfile = state.hmeProfiles[0]?.id || "";
      }
      renderHmeProfiles();
      renderHmeProfile();
      elements.hmeSessionMessage.textContent = currentHmeProfile()?.configured
        ? "已读取保存的会话，可点击验证。"
        : "尚未导入网页会话。";
    } catch (error) {
      elements.hmeSessionMessage.textContent = error.message || "读取 HME 会话状态失败";
      setAdminNotice(error.message || "读取 HME 会话状态失败", true);
    } finally {
      setHmeBusy(false);
    }
  }

  function renderHmeProfiles() {
    elements.hmeProfiles.replaceChildren();
    state.hmeProfiles.forEach((profile) => {
      const button = document.createElement("button");
      button.type = "button";
      button.className = "admin-hme-profile";
      button.dataset.hmeProfile = profile.id || "";
      button.classList.toggle("is-active", profile.id === state.hmeProfile);

      const copy = document.createElement("span");
      const label = document.createElement("strong");
      label.textContent = profile.label || "未命名账号";
      const account = document.createElement("small");
      account.textContent = profile.account || "";
      copy.append(label, account);

      const status = document.createElement("em");
      status.textContent = profile.configured && profile.validConfig !== false ? "已导入" : "未导入";
      button.append(copy, status);
      elements.hmeProfiles.appendChild(button);
    });
    if (!state.hmeProfiles.length) {
      elements.hmeProfiles.innerHTML = '<p class="admin-empty-state">没有可用的 iCloud 账号。</p>';
    }
  }

  function selectHmeProfile(profileId) {
    if (!state.hmeProfiles.some((profile) => profile.id === profileId) || state.hmeBusy) return;
    state.hmeProfile = profileId;
    state.hmeCheck = null;
    elements.hmeSessionText.value = "";
    elements.hmeOutput.value = "";
    renderHmeProfiles();
    renderHmeProfile();
  }

  function currentHmeProfile() {
    return state.hmeProfiles.find((profile) => profile.id === state.hmeProfile) || null;
  }

  function renderHmeProfile() {
    const profile = currentHmeProfile();
    const configured = Boolean(profile?.configured && profile?.validConfig !== false);
    elements.hmeProfileTitle.textContent = profile?.label || "选择创建账户";
    elements.hmeProfileAccount.textContent = profile?.account || "会话只保存在服务端数据目录。";
    elements.hmeStatus.textContent = configured ? "已导入" : "未导入";
    elements.hmeStatus.classList.toggle("is-ready", configured);
    elements.hmeMetrics.hidden = !state.hmeCheck;
    elements.hmeForwardTo.textContent = state.hmeCheck?.selectedForwardTo || "未返回";
    elements.hmeAliasCount.textContent = state.hmeCheck ? String(state.hmeCheck.aliasCount ?? 0) : "—";
    if (!configured) {
      elements.hmeCreateMessage.textContent = "请先导入并验证当前账号的网页会话。";
    }
    updateHmeButtons();
  }

  async function importHmeSession() {
    if (state.hmeBusy || !state.hmeProfile) return;
    const text = elements.hmeSessionText.value.trim();
    if (!text) {
      elements.hmeSessionMessage.textContent = "请先粘贴 /v2/hme/list 请求的 cURL 或 HAR。";
      elements.hmeSessionText.focus();
      return;
    }
    setHmeBusy(true);
    elements.hmeSessionMessage.textContent = "正在验证 iCloud 网页会话...";
    try {
      const payload = await adminRequest("/api/admin/hme/session/import", {
        profile: state.hmeProfile,
        text
      }, "导入 iCloud 网页会话失败");
      replaceHmeProfile(payload.profile);
      state.hmeCheck = payload.check || null;
      elements.hmeSessionText.value = "";
      elements.hmeSessionMessage.textContent = payload.message || "iCloud 网页会话已导入。";
      elements.hmeCreateMessage.textContent = "会话有效，可以创建新的隐私邮箱。";
      renderHmeProfiles();
      renderHmeProfile();
      setAdminNotice("iCloud 网页会话已验证");
    } catch (error) {
      elements.hmeSessionMessage.textContent = error.message || "导入 iCloud 网页会话失败";
      setAdminNotice(error.message || "导入 iCloud 网页会话失败", true);
    } finally {
      setHmeBusy(false);
    }
  }

  async function checkHmeSession() {
    if (state.hmeBusy || !state.hmeProfile) return;
    setHmeBusy(true);
    elements.hmeSessionMessage.textContent = "正在连接 iCloud 验证会话...";
    try {
      const payload = await adminRequest("/api/admin/hme/session/check", {
        profile: state.hmeProfile
      }, "iCloud 网页会话验证失败");
      state.hmeCheck = payload.check || null;
      elements.hmeSessionMessage.textContent = payload.message || "iCloud 网页会话有效。";
      elements.hmeCreateMessage.textContent = "会话有效，可以创建新的隐私邮箱。";
      renderHmeProfile();
      setAdminNotice("iCloud 网页会话有效");
    } catch (error) {
      state.hmeCheck = null;
      elements.hmeSessionMessage.textContent = error.message || "iCloud 网页会话验证失败";
      elements.hmeCreateMessage.textContent = "会话不可用，请重新导入。";
      renderHmeProfile();
      setAdminNotice(error.message || "iCloud 网页会话验证失败", true);
    } finally {
      setHmeBusy(false);
    }
  }

  async function createHmeAlias() {
    if (state.hmeBusy || !state.hmeProfile || !currentHmeProfile()?.configured) return;
    setHmeBusy(true);
    elements.hmeOutput.value = "";
    elements.hmeCreateMessage.textContent = "正在向 iCloud 申请并保留新地址...";
    try {
      const payload = await adminRequest("/api/admin/hme/aliases", {
        profile: state.hmeProfile,
        label: elements.hmeLabel.value.trim() || "验证码收件台",
        note: elements.hmeNote.value.trim()
      }, "创建隐私邮箱失败");
      elements.hmeOutput.value = payload.credential || "";
      elements.hmeCreateMessage.textContent = payload.message || "隐私邮箱已创建。";
      if (state.hmeCheck && Number.isFinite(Number(state.hmeCheck.aliasCount))) {
        state.hmeCheck.aliasCount = Number(state.hmeCheck.aliasCount) + 1;
      }
      renderHmeProfile();
      setStatus("隐私邮箱已创建");
      setAdminNotice("隐私邮箱已创建");
    } catch (error) {
      elements.hmeCreateMessage.textContent = error.message || "创建隐私邮箱失败";
      setAdminNotice(error.message || "创建隐私邮箱失败", true);
    } finally {
      setHmeBusy(false);
    }
  }

  function replaceHmeProfile(profile) {
    if (!profile?.id) return;
    const index = state.hmeProfiles.findIndex((item) => item.id === profile.id);
    if (index >= 0) state.hmeProfiles.splice(index, 1, profile);
  }

  async function copyHmeOutput() {
    if (!elements.hmeOutput.value) return;
    try {
      await writeClipboardText(elements.hmeOutput.value);
      elements.hmeCreateMessage.textContent = "取件凭证已复制。";
    } catch (error) {
      elements.hmeOutput.select();
      elements.hmeCreateMessage.textContent = "自动复制失败，请手动复制。";
    }
  }

  function setHmeBusy(isBusy) {
    state.hmeBusy = isBusy;
    updateHmeButtons();
  }

  function updateHmeButtons() {
    const configured = Boolean(currentHmeProfile()?.configured && currentHmeProfile()?.validConfig !== false);
    elements.hmeCheck.disabled = state.hmeBusy || !configured;
    elements.hmeImport.disabled = state.hmeBusy || !state.hmeProfile;
    elements.hmeCreate.disabled = state.hmeBusy || !configured;
    elements.hmeCopy.disabled = state.hmeBusy || !elements.hmeOutput.value;
    elements.hmeImport.textContent = state.hmeBusy ? "处理中..." : "导入并验证";
    elements.hmeCreate.textContent = state.hmeBusy ? "处理中..." : "创建隐私邮箱";
    elements.hmeProfiles.querySelectorAll("button").forEach((button) => {
      button.disabled = state.hmeBusy;
    });
  }

  function setKeyBusy(isBusy) {
    state.keyBusy = isBusy;
    elements.generateKey.disabled = isBusy;
    elements.resetKey.disabled = isBusy;
    elements.generateKey.textContent = isBusy ? "处理中..." : "生成";
    elements.resetKey.textContent = isBusy ? "处理中..." : "重置";
  }

  async function copyAdminOutput() {
    if (!elements.output.value) return;
    try {
      await writeClipboardText(elements.output.value);
      elements.keyMessage.textContent = "已复制，可直接发给使用者。";
    } catch (error) {
      elements.output.select();
      elements.keyMessage.textContent = "自动复制失败，请手动复制。";
    }
  }

  async function writeClipboardText(value) {
    const textarea = document.createElement("textarea");
    textarea.value = value;
    textarea.setAttribute("readonly", "");
    textarea.style.position = "fixed";
    textarea.style.left = "-9999px";
    textarea.style.top = "0";
    document.body.appendChild(textarea);
    textarea.select();
    const copied = document.execCommand("copy");
    textarea.remove();
    if (copied) return;

    if (navigator.clipboard && typeof navigator.clipboard.writeText === "function") {
      try {
        await navigator.clipboard.writeText(value);
        return;
      } catch (error) {
        // 由调用方显示复制失败，避免掩盖权限或浏览器限制。
      }
    }
    throw new Error("浏览器拒绝复制操作");
  }

  async function adminRequest(url, body, fallbackMessage) {
    const response = await fetch(url, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "Authorization": `Bearer ${state.token}`
      },
      body: JSON.stringify(body)
    });
    const payload = await readJsonResponse(response, fallbackMessage);
    if (response.status === 401) {
      expireAdminSession(payload.message || "管理员登录已失效，请重新输入密码。");
      throw new Error(payload.message || "管理员登录已失效，请重新输入密码。");
    }
    if (!payload.ok) throw new Error(payload.message || fallbackMessage);
    return payload;
  }

  function expireAdminSession(message) {
    clearAdminSession();
    showKeyLanding();
    elements.loginMessage.textContent = message;
  }

  function clearAdminSession() {
    state.listRequestId += 1;
    state.detailRequestId += 1;
    state.token = "";
    state.role = "";
    state.accounts = [];
    state.account = "all";
    state.page = 1;
    state.totalPages = 1;
    state.query = "";
    state.selectedKey = "";
    state.currentMail = null;
    state.mailLoaded = false;
    state.isTranslated = false;
    state.isTranslating = false;
    state.hmeProfiles = [];
    state.hmeProfile = "";
    state.hmeCheck = null;
    state.hmeLoaded = false;
    state.hmeBusy = false;
    elements.accountList.replaceChildren();
    elements.mailItems.innerHTML = '<p class="admin-empty-state">登录后载入邮件。</p>';
    elements.mailCredentials.hidden = true;
    elements.output.value = "";
    elements.hmeProfiles.innerHTML = '<p class="admin-empty-state">正在读取账号配置。</p>';
    elements.hmeSessionText.value = "";
    elements.hmeOutput.value = "";
    elements.hmeMetrics.hidden = true;
    elements.password.disabled = false;
    elements.password.placeholder = "输入管理员密码";
  }

  function mailKey(mail) {
    return `${mail.account || ""}:${mail.uid || ""}`;
  }

  function senderName(value) {
    const text = String(value || "未知发件人").trim();
    const beforeAddress = text.split("<", 1)[0].replace(/^['"]|['"]$/g, "").trim();
    if (beforeAddress) return beforeAddress;
    const address = (text.match(/<([^>]+)>/) || [null, text])[1];
    return String(address).split("@", 1)[0] || "未知发件人";
  }

  function senderInitial(value) {
    const name = senderName(value);
    return Array.from(name.trim())[0]?.toUpperCase() || "邮";
  }

  function compactDate(value) {
    const text = String(value || "");
    return text.length >= 16 ? `${text.slice(5, 10)} ${text.slice(11, 16)}` : text;
  }
})();
