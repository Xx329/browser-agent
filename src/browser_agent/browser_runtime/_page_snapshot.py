"""Main-frame document read used by the browser runtime."""

READ_PAGE_SNAPSHOT = r"""
({maxTextCharacters, maxElements}) => {
    const interactiveRoles = [
        "button", "link", "checkbox", "combobox", "listbox", "menuitem",
        "menuitemcheckbox", "menuitemradio", "option", "radio", "searchbox",
        "slider", "spinbutton", "switch", "tab", "textbox", "treeitem",
    ];
    const selector = [
        "a[href]", "button", "input", "textarea", "select", "summary",
        "[contenteditable]:not([contenteditable='false'])",
        ...interactiveRoles.map(role => "[role~='" + role + "']"),
    ].join(",");
    const nativeRoles = {
        a: "link", button: "button", select: "combobox", summary: "button",
        textarea: "textbox",
    };
    const inputRoles = {
        button: "button", checkbox: "checkbox", image: "button", number: "spinbutton",
        radio: "radio", range: "slider", reset: "button", search: "searchbox",
        submit: "button",
    };
    // Avoid splitting a UTF-16 surrogate pair at a payload boundary.
    const truncate = (value, limit) =>
        value.slice(0, limit).replace(/[\uD800-\uDBFF]$/, "");
    const rendered = element => element.checkVisibility({
        opacityProperty: true,
        visibilityProperty: true,
    });
    const labelOf = (element, tag) => {
        const referenceIds = element.getAttribute("aria-labelledby")?.trim()
            .split(/\s+/);
        const referencedLabel = referenceIds?.map(id =>
            document.getElementById(id)?.textContent?.trim() ?? ""
        ).filter(Boolean).join(" ");
        const formLabel = Array.from(element.labels ?? [], label =>
            label.innerText.trim()
        ).filter(Boolean).join(" ");
        const displayedText = ["input", "textarea", "select"].includes(tag)
            ? null : element.innerText;
        const isInputButton = tag === "input"
            && ["button", "reset", "submit"].includes(element.type);
        const buttonText = isInputButton ? element.getAttribute("value") : null;
        const label = [
            referencedLabel,
            element.getAttribute("aria-label"),
            formLabel,
            element.getAttribute("alt"),
            displayedText,
            buttonText,
            element.getAttribute("placeholder"),
            element.getAttribute("title"),
        ].find(value => value?.trim()) ?? "";
        return truncate(label.replace(/\s+/g, " ").trim(), 200);
    };

    const elements = [];
    for (const element of document.querySelectorAll(selector)) {
        const tag = element.localName;
        if ((tag === "input" && element.type === "hidden")
            || element.closest("[inert]") || !rendered(element)) {
            continue;
        }
        const explicitRole = element.getAttribute("role")?.trim().split(/\s+/)
            .find(role => interactiveRoles.includes(role));
        let role = explicitRole || nativeRoles[tag] || "textbox";
        if (!explicitRole && tag === "input") {
            role = inputRoles[element.type] || "textbox";
        }
        const isListbox = tag === "select" && (element.multiple || element.size > 1);
        if (!explicitRole && isListbox) {
            role = "listbox";
        }
        const href = tag === "a" && /^https?:\/\//i.test(element.href)
            ? element.href : null;
        elements.push({
            tag,
            role,
            label: labelOf(element, tag),
            dom_id: element.id && element.id.length <= 200 ? element.id : null,
            disabled: element.matches(":disabled")
                || element.closest("[aria-disabled='true']") !== null,
            href,
            input_type: tag === "input" ? element.type : null,
            submits_form: Boolean(element.form)
                && ["submit", "image"].includes(element.type),
        });
        if (elements.length === maxElements) {
            break;
        }
    }

    // innerText falls back to textContent for display:none, so guard that case.
    const body = document.body;
    const text = body?.checkVisibility() ? body.innerText.trim() : "";
    return {
        url: document.URL,
        title: document.title,
        visible_text: truncate(text, maxTextCharacters),
        interactive_elements: elements,
    };
}
"""
