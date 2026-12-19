"""Read the existing Hermes picker inside the Hermes interpreter; emit public IDs only."""
import json
import sys


def main():
    from hermes_cli.config import get_compatible_custom_providers, load_config
    from hermes_cli.env_loader import load_hermes_dotenv
    from hermes_cli.model_switch_providers import list_picker_providers

    load_hermes_dotenv()
    config = load_config()
    model = config.get('model') or {}
    if not isinstance(model, dict):
        model = {'default': model}
    provider = str(model.get('provider') or '')
    current = str(model.get('default') or '')
    catalog_config = config.get('model_catalog') or {}
    rows = list_picker_providers(
        current_provider=provider, current_base_url=str(model.get('base_url') or ''),
        current_model=current, user_providers=config.get('providers'),
        custom_providers=get_compatible_custom_providers(config),
        excluded_providers=catalog_config.get('excluded_providers') if isinstance(catalog_config, dict) else None,
        non_blocking_catalogs=True, include_moa=False,
        probe_custom_providers=False, probe_current_custom_provider=False,
    )
    providers = [
        {'id': row['slug'], 'name': row['name'], 'models': list(dict.fromkeys(row['models']))}
        for row in rows if row.get('slug') and row.get('models')
    ]
    if provider and provider != 'auto' and current:
        match = next((row for row in providers if row['id'] == provider), None)
        if match is None:
            providers.insert(0, {'id': provider, 'name': provider, 'models': [current]})
        elif current not in match['models']:
            match['models'].insert(0, current)
    print('OVERLAY_CATALOG ' + json.dumps({'default_provider': provider, 'providers': providers}))


if __name__ == '__main__':
    if len(sys.argv) > 1 and sys.argv[1]:
        sys.path.insert(0, sys.argv[1])
    main()
