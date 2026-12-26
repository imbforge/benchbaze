# BenchBaze

BenchBaze is a Django-based laboratory inventory and purchasing management system. It provides a highly customized Django admin experience for managing biological collection items, approvals, GMO compliance (AKA Formblatt Z in Germany), purchasing, user access, as well as an built-in DNA map viewer.

## Key features

- Inventory management for plasmids, cell lines, strains (yeast and bacteria), oligos, antibodies, viruses, and related assets
- Purchasing and order tracking workflows
- Approval forms and document attachments
- GMO compliance support for German laboratories
- Custom user roles and OIDC-aware authentication
- Open Vector Editor (OVE) integration for DNA map visualization
- REST API endpoints for frontend integration

## Repository structure

- `config/` - Django configuration, settings, URL routing, and WSGI entrypoint
- `collection/` - inventory app modules for biological collections and shared utilities
- `purchasing/` - purchasing, orders, cost units, and hazardous materials support
- `approval/` - approval workflows and forms
- `common/` - shared models, admin site customizations, authentication backends, and utilities
- `formz/` - form-related models and management logic
- `frontend/` - Vue 3 + Vite frontend project used for client-side UI components (very much in development)
- `requirements/` - Python dependency manifests and environment definitions
- `templates/` - Django templates used by the admin and authentication views
- `staticfiles/` - static assets
- `uploads/` - media upload directory

## Technology stack

- Python 3.11
- Django 4.2
- PostgreSQL
- Vue 3 + Vite for frontend UI
- Mozilla Django OIDC for authentication
- django-guardian for object permissions
- django-import-export, djangoql, django-simple-history, background_task
- Open Vector Editor (OVE) integration for DNA map support

## Setup

### 1. Create `private_settings.py`

Copy the template and update the values for your environment:

```bash
cp config/private_settings_template.py config/private_settings.py
```

Edit `config/private_settings.py` to set relevant values for your database, email, and other environment-specific settings.


### 2. Install Python dependencies

Conda supplies Python and external tools that are not distributed through
PyPI:

```bash
conda env create -f requirements/py3.11/conda.yml
conda activate benchbaze-py3.11.15
uv --version
```

Install the Python runtime dependencies into the active Conda environment:

```bash
UV_PROJECT_ENVIRONMENT="$CONDA_PREFIX" uv sync \
  --project requirements/py3.11 \
  --inexact
```

For development dependencies:

```bash
UV_PROJECT_ENVIRONMENT="$CONDA_PREFIX" uv sync \
  --project requirements/py3.11 \
  --group dev \
  --inexact
```

For this Conda-based workflow, set `UV_PROJECT_ENVIRONMENT="$CONDA_PREFIX"` so
uv installs into the active Conda environment; uv's `--active` option does not
reliably recognize Conda environments. Keep `--inexact` so uv does not remove
packages managed by Conda.

For production, install without development dependencies and use the committed
lock file:

```bash
UV_PROJECT_ENVIRONMENT="$CONDA_PREFIX" uv sync \
  --project requirements/py3.11 \
  --frozen \
  --no-dev \
  --inexact
```

When dependencies change, update `requirements/py3.11/pyproject.toml` and
regenerate the lock file:

```bash
uv lock --project requirements/py3.11
```

### 3. Initialize the database

Check the Django configuration:

```bash
python manage.py check
```

Create and migrate the PostgreSQL database:

```bash
python manage.py migrate
```

Create the initial tenant and its superuser. Set `DJANGO_SUPERUSER_EMAIL` and
`DJANGO_SUPERUSER_PASSWORD` in your environment first. Optionally set
`DEFAULT_TENANT_DOMAIN` to the tenant's hostname; it defaults to `localhost`.
The command skips creation if a tenant already exists.

```bash
python manage.py create_default_tenant
```

### 4. Collect static assets

```bash
python manage.py collectstatic --noinput
```

## Running the application

For local development, use Django's built-in server:

```bash
python manage.py runserver
```

## License

See `LICENSE` for project licensing details.
