document.addEventListener("DOMContentLoaded", () => {
    const preset = document.querySelector("#id_layout_preset");
    if (!preset) return;

    // Visual layout cards
    const wrapper = document.createElement("div");
    wrapper.className = "category-layout-presets";

    Array.from(preset.options).forEach((option) => {
        if (!option.value) return;

        const count = Number(option.value.replace("layout_", ""));
        const card = document.createElement("div");
        card.className =
            "category-layout-option" +
            (preset.value === option.value ? " active" : "");

        const preview = document.createElement("div");
        preview.className = `category-layout-preview ${option.value}`;

        for (let i = 0; i < count; i++) {
            preview.appendChild(document.createElement("span"));
        }

        const label = document.createElement("strong");
        label.textContent = option.textContent;

        card.append(preview, label);

        card.addEventListener("click", () => {
            preset.value = option.value;
            preset.dispatchEvent(new Event("change", { bubbles: true }));

            wrapper
                .querySelectorAll(".category-layout-option")
                .forEach((el) => el.classList.remove("active"));

            card.classList.add("active");
        });

        wrapper.appendChild(card);
    });

    preset.insertAdjacentElement("afterend", wrapper);

    // Inline limit
    const inlineGroup =
        document.querySelector("#categorysectionitem_set-group") ||
        document.querySelector(".inline-group");

    if (!inlineGroup) return;

    const getLimit = () => {
        const match = preset.value.match(/^layout_(\d+)$/);
        return match ? Number(match[1]) : 6;
    };

    const countCategories = () => {
        const rows = Array.from(
            inlineGroup.querySelectorAll("tr.form-row")
        ).filter((row) => !row.classList.contains("empty-form"));

        return rows.filter((row) => {
            const del = row.querySelector('input[name$="-DELETE"]');
            if (del && del.checked) return false;

            const category = row.querySelector('[name$="-category"]');
            return Boolean(category && category.value);
        }).length;
    };

    const updateLimit = () => {
        const count = countCategories();
        const limit = getLimit();

        const addRow = inlineGroup.querySelector(".add-row");
        if (addRow) {
            addRow.style.display = count >= limit ? "none" : "";
        }
    };

    preset.addEventListener("change", updateLimit);
    inlineGroup.addEventListener("change", updateLimit);
    inlineGroup.addEventListener("input", updateLimit);

    // Select2 / Django inline DOM changes
    const observer = new MutationObserver(updateLimit);
    observer.observe(inlineGroup, {
        childList: true,
        subtree: true,
        attributes: true,
        attributeFilter: ["value", "checked"],
    });

    if (window.django?.jQuery) {
        window.django.jQuery(document).on(
            "select2:select select2:clear formset:added formset:removed",
            updateLimit
        );
    }

    updateLimit();
});
