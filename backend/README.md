# Health Facility Feedback System

A Django application for collecting anonymous health facility feedback through QR-code-driven forms and reviewing submissions through a secure staff dashboard.

## Features

- Anonymous public feedback form with optional demographic fields
- Facility management with auto-generated QR codes
- Secure staff dashboard for analytics and submission review
- Filterable exports to CSV and Excel
- Basic IP rate limiting for spam protection
- PostgreSQL-ready configuration for local and production deployments

## Project Structure

```text
backend/
  config/
  dashboard/
  facilities/
  feedback/
  static/
  templates/
```

## Local Setup

1. Create and activate a virtual environment.
2. Install dependencies:

```bash
pip install -r requirements.txt
```

3. Create a PostgreSQL database named `health_feedback`.
4. Copy `.env.example` values into your environment.
5. Run migrations:

```bash
python manage.py migrate
```

6. Seed facilities:

```bash
python manage.py seed_facilities
```

7. Create an admin user:

```bash
python manage.py createsuperuser
```

8. Start the development server:

```bash
python manage.py runserver
```

## Key URLs

- Public feedback form: `/feedback/`
- Example QR target: `/feedback/?facility_id=1`
- Staff dashboard: `/dashboard/`
- Django admin: `/admin/`

## Dashboard roles

Existing accounts keep their credentials and facility assignments. The application
reads roles from Django's existing account flags:

| Role | Existing account type | Data scope | Accounts they can manage |
| --- | --- | --- | --- |
| Administrator | Superuser | All facilities | All roles |
| CRHE Staff | Staff account without superuser status | All facilities | Facility Staff only |
| Facility Staff | Non-staff account | Assigned facility | Own profile and password |

Use **Users** in the dashboard to create accounts, assign or reassign facilities,
reset passwords, and edit account status. Facility Staff accounts require a
facility when created or edited. Legacy accounts without a facility have no
facility data access. Existing dashboard access settings and facility-level
operational permissions are retained.

CRHE Staff may create other CRHE Staff accounts. The Users list, editing, and
password resets for those accounts are reserved for Administrators.

Account changes, role changes, password resets and activations/deactivations are
recorded in the existing audit log. Account deactivation preserves the account
and audit history. The last active Administrator cannot be demoted or deactivated.
Promoting an existing account invalidates its password and sessions, so an
Administrator must set a fresh password before that user signs in again.

Only Administrators can enter Django admin, which offers read-only account
inspection. Account management takes place in the dashboard. Only Administrators
can change restricted intelligence settings or manage deleted feedback.

The role changes require no new database migration. Before deployment, verify
that an active Django superuser is available and apply any pending migrations,
including the submission lifecycle migration. Run `collectstatic --noinput` to
deploy the password visibility script.

## Submission record management

Each completed form creates one `Feedback` record with structured answers and related
`RatingResponse` rows. Administrators can manage
these records from the Active and Deleted Submissions tabs. Bulk selection covers the
current page, with a maximum of 10 submissions per request. Every action requires
a reason. Choose **Other** with an explanation when no preset deletion reason fits.

Existing direct or group permissions do not grant non-Administrators access to
deleted records, deletion or restoration.

Deletion and restoration use row locks and a single database transaction for
the status changes and audit events. A submission's history records the actor,
timestamp, reason, explanation and status transition, with a shared reference
for bulk operations. Django admin is read-only for feedback and ratings.
Facilities and collection sessions with retained feedback are protected from
removal. Earlier spreadsheet-import rollbacks keep their own inactive status.

Live dashboards, CSV/Excel exports and session counts use active submissions.
New intelligence reports use the same rule for parent submissions, ratings and
free text. Existing report versions and PDFs generated from those versions are
historical snapshots. Report details flag later changes in the version's period
and scope. The existing draft regeneration workflow creates a new version using
current eligibility while preserving previous snapshots. Restoration uses the
original collection timestamps. The dashboard reads live data and requires no
cache invalidation.

### Production rollout

Take a fresh PostgreSQL logical backup using the existing backup procedure.
Deploy the code and run the following from the backend directory in the production
environment before restarting the application service:

```bash
python manage.py migrate
python manage.py collectstatic --noinput
python manage.py check
```

Migration `feedback/0021_submission_lifecycle.py` adds deletion metadata, permissions
and the audit reference. Existing active submissions and their answers are retained.
Verify one lifecycle using a designated test submission and an Administrator account.

If rollback is necessary after lifecycle actions have occurred, retain the migrated
schema and history and plan the rollback with the database owner. Older application
code ignores the deletion timestamp and can include deleted submissions in reporting.
Reversing the migration drops deletion metadata and audit links. Disable the workflow
or use a forward fix while preserving the backup and audit data.

## Production Notes

- Set `DJANGO_DEBUG=False`
- Use a strong `DJANGO_SECRET_KEY`
- Set `DJANGO_ALLOWED_HOSTS` and `DJANGO_CSRF_TRUSTED_ORIGINS`
- Enable `DJANGO_SECURE_SSL_REDIRECT=True` behind HTTPS
- Run `python manage.py collectstatic`
