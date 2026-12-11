<#macro registrationLayout bodyClass="" displayInfo=false displayMessage=true displayRequiredFields=false subtitle="">
<!DOCTYPE html>
<html class="${properties.kcHtmlClass!}" lang="${lang}">
<head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <meta name="robots" content="noindex, nofollow">
    <title>${title!}</title>
    <link rel="icon" href="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 16 16'%3E%3Crect width='16' height='16' rx='4' fill='%23111113'/%3E%3C/svg%3E">
    <#list properties.styles?split(' ') as style>
        <link href="${url.resourcesPath}/${style}" rel="stylesheet">
    </#list>
    <script type="importmap">
        {
            "imports": {
                "rfc4648": "${url.resourcesCommonPath}/vendor/rfc4648/rfc4648.js"
            }
        }
    </script>
    <#if scripts??>
        <#list scripts as script>
            <script src="${script}" type="text/javascript"></script>
        </#list>
    </#if>
    <script type="module">
        <#outputformat "JavaScript">
        import { startSessionPolling } from ${(url.resourcesPath + "/js/authChecker.js")?c};

        startSessionPolling(
            ${url.ssoLoginInOtherTabsUrl?c}
        );
        </#outputformat>
    </script>
    <#if authenticationSession??>
        <script type="module">
            <#outputformat "JavaScript">
            import { checkAuthSession } from ${(url.resourcesPath + "/js/authChecker.js")?c};

            checkAuthSession(
                ${authenticationSession.authSessionIdHash?c}
            );
            </#outputformat>
        </script>
    </#if>
</head>

<body class="${properties.kcBodyClass!} ${bodyClass}" data-page-id="login-${pageId}">
    <header class="fh-topbar">
        <span class="fh-mark fh-mark-small" aria-hidden="true"></span>
        <span class="fh-brand">${realm.displayName!"Founding Harness"}</span>
        <span class="fh-brand-sub">/ Admin</span>
    </header>

    <main class="fh-stage">
        <div class="fh-card">
            <div class="fh-logo" aria-hidden="true"><span class="fh-mark fh-mark-inverted"></span></div>

            <h1 id="kc-page-title" class="fh-title"><#nested "header"></h1>
            <#if subtitle?has_content>
                <p class="fh-subtitle">${subtitle}</p>
            </#if>

            <#if auth?has_content && auth.showUsername() && !auth.showResetCredentials()>
                <#nested "show-username">
                <div id="kc-username" class="fh-attempted">
                    <span id="kc-attempted-username" class="fh-attempted-name">${auth.attemptedUsername}</span>
                    <a id="reset-login" class="fh-link" href="${url.loginRestartFlowUrl}">${msg("restartLogin")}</a>
                </div>
            </#if>

            <#if displayMessage && message?has_content && (message.type != 'warning' || !isAppInitiatedAction??)>
                <div class="${properties.kcAlertClass!} fh-alert-${message.type}" role="alert">
                    <span class="${properties.kcAlertTitleClass!}">${kcSanitize(message.summary)?no_esc}</span>
                </div>
            </#if>

            <div id="kc-content" class="fh-content">
                <#nested "form">

                <#if auth?has_content && auth.showTryAnotherWayLink()>
                    <form id="kc-select-try-another-way-form" action="${url.loginAction}" method="post">
                        <input type="hidden" name="tryAnotherWay" value="on">
                        <button type="submit" class="fh-link fh-link-button">${msg("doTryAnotherWay")}</button>
                    </form>
                </#if>

                <#nested "socialProviders">

                <#if displayInfo>
                    <div id="kc-info" class="${properties.kcSignUpClass!}">
                        <#nested "info">
                    </div>
                </#if>
            </div>

            <footer class="fh-card-footer">
                <span class="fh-dot" aria-hidden="true"></span>${msg("securedBy")}
            </footer>
        </div>
    </main>

    <p class="fh-legal">${msg("staffOnly")}</p>
</body>
</html>
</#macro>
