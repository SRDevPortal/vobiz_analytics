app_name = "vobiz_analytics"
app_title = "Vobiz Analytics"
app_publisher = "SRIAAS"
app_description = "Encounter sales, fulfilment and team analytics"
app_email = "webdevelopersriaas@gmail.com"
app_license = "Proprietary"

before_install = "vobiz_analytics.install.preflight"
after_install = "vobiz_analytics.install.ensure_fields"
before_migrate = "vobiz_analytics.roles.migrate_role_mappings"
after_migrate = "vobiz_analytics.install.ensure_fields"

page_js = {"vobiz-agent-analytics": "public/js/analytics_v2.js"}
doctype_js = {"Vobiz User Mapping": "public/js/mapping.js"}
doc_events = {"Vobiz User Mapping": {"validate": "vobiz_analytics.targets.validate_mapping"}}
doctype_js["SRIAAS Role Permission Settings"] = "public/js/access_settings.js"
doc_events["SRIAAS Role Permission Settings"] = {"validate": "vobiz_analytics.roles.validate_settings"}
doc_events["Vobiz Analytics Settings"] = {
    "validate": "vobiz_analytics.snapshot.validate_settings",
    "on_update": "vobiz_analytics.snapshot.sync_schedule",
}

override_whitelisted_methods = {
    "vobiz_click_to_call.api.console.get_analytics": "vobiz_analytics.api.legacy_activity",
    "vobiz_click_to_call.api.console.get_call_performance": "vobiz_analytics.api.legacy_activity",
}

# Preserve versioned results across ordinary site cache clears until their TTL.
persistent_cache_keys = ["va-day:"]
