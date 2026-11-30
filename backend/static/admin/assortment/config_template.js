(function () {
    function clearAndFill(select, placeholder, values) {
        if (!select) return;

        const current = select.value;
        select.innerHTML = "";

        const first = document.createElement("option");
        first.value = "";
        first.textContent = placeholder;
        select.appendChild(first);

        values.forEach(function (value) {
            const opt = document.createElement("option");
            opt.value = value;
            opt.textContent = value;
            if (value === current) opt.selected = true;
            select.appendChild(opt);
        });
    }

    async function loadChoices(resetGroup, resetSubgroup) {
        const categorySelect = document.getElementById("id_category_name");
        const groupSelect = document.getElementById("id_product_group");
        const subgroupSelect = document.getElementById("id_product_subgroup");

        if (!categorySelect || !groupSelect || !subgroupSelect) return;

        const category = categorySelect.value || "";
        const group = resetGroup ? "" : (groupSelect.value || "");

        const url = `/assortment/config-choices/?category=${encodeURIComponent(category)}&group=${encodeURIComponent(group)}`;

        try {
            const res = await fetch(url);
            const data = await res.json();

            if (resetGroup) {
                groupSelect.value = "";
            }
            if (resetSubgroup) {
                subgroupSelect.value = "";
            }

            clearAndFill(groupSelect, "Barcha guruhlar / tanlang", data.groups || []);
            clearAndFill(subgroupSelect, "Barcha ichki guruhlar / tanlang", data.subgroups || []);
        } catch (err) {
            console.error("Config choices load error", err);
        }
    }

    document.addEventListener("DOMContentLoaded", function () {
        const categorySelect = document.getElementById("id_category_name");
        const groupSelect = document.getElementById("id_product_group");

        if (categorySelect) {
            categorySelect.addEventListener("change", function () {
                loadChoices(true, true);
            });
        }

        if (groupSelect) {
            groupSelect.addEventListener("change", function () {
                loadChoices(false, true);
            });
        }
    });
})();
