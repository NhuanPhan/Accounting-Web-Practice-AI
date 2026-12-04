# Local and hosted execution

## Local pilot

Install Python 3.11 or later and run `.\run-local.ps1` from PowerShell in the repository. Open [the local application](http://127.0.0.1:8000). The app creates the SQLite schema on startup and uses the Windows local application-data directory by default when started with the script.

For direct Django startup, set `ACCOUNTING_DATA_DIR` to a private directory and run `python manage.py migrate` followed by `python manage.py runserver 127.0.0.1:8000`. See [environment settings](../.env.example) for the variables to set in your shell or host control panel.

## Hosted demo

For a small free-tier demo, use a Python web service with HTTPS, a PostgreSQL database and private S3-compatible storage. For example, Render can host Django while Supabase provides PostgreSQL and a private storage bucket. Confirm current quotas, payment requirements and suitability before setting up the account. [Render Django](https://render.com/docs/deploy-django) · [Render Free](https://render.com/docs/free) · [Supabase Pricing](https://supabase.com/pricing)

1. Create a PostgreSQL instance and a private bucket. Use a Supabase S3 endpoint and region from the storage dashboard if choosing that provider. Set credentials through the host's secret manager. [Supabase S3 authentication](https://supabase.com/docs/guides/storage/s3/authentication)
2. Set the deployment variables in `.env.example`. Use a unique secret key, HTTPS, explicit hosts, PostgreSQL, private storage and WhiteNoise. Only enable the proxy header setting when your TLS proxy overwrites that header on incoming requests.
3. Install dependencies and collect static files. Apply migrations before accepting requests. Deploy the optional Linux server using the commands below.

```sh
python -m pip install -r requirements-deploy.txt
python manage.py collectstatic --noinput
python manage.py migrate
gunicorn accounting.wsgi:application --bind "0.0.0.0:${PORT:-8000}" --workers 1 --threads 2 --timeout 120
```

Use a single migration job when your host separates build and deployment steps. With a single demo instance and a host that starts each release sequentially, migrations can run immediately before Gunicorn. Keep generated static files with the application and store original documents and generated Excel in private storage.

## Release checks

Use this branch order for a release.

1. Open the feature branch pull request against `staging`. In the description, list the affected modules, any database migrations, and where to find the test evidence.
2. Review the changes and check **Deployment evidence** on the proposed commit before merging into `staging`. Test the staging build with sample data, including upload, Excel download and cross-company access.
3. After staging verification, open a pull request from `staging` to `main`. Use the staging test results to decide whether to approve the release.

Database backups and uploaded files belong in private storage outside the application branches.

- The **Deployment evidence** workflow runs Django and Playwright on every branch push and can also be run from GitHub Actions. After pushing the workflow, set the Render service's **Auto-Deploy** to **After CI Checks Pass**. Render then uses the check result when deciding whether to auto-deploy each new commit on its linked branch. [Render CI integration](https://render.com/docs/deploys#integrating-with-ci)
- For a dashboard-initiated manual deploy, first run the workflow on the branch or commit you will deploy and check that the evidence passed. Render treats dashboard manual deploys independently of the auto-deploy checks. [Test evidence instructions](TEST_AUTOMATION.md#save-deployment-test-evidence)
- Create two test companies. Verify that an unrelated account receives 404 for another company's batch, original file and saved export links. Confirm that a viewer can read its company's history and receives 403 for mutation requests.
- Test a synthetic upload, restart the service, then open History and download the saved workbook again. A production or cloud deployment should keep the workbook and original files across restarts.
- Back up the database and private objects together. For the free demo, verify recovery on a separate synthetic workspace before inviting testers. Supabase Free database backups need manual handling and database backups do not include Storage objects. [Supabase Backups](https://supabase.com/docs/guides/platform/backups)

The hosted configuration is prepared for a deployment test. The local development workflow and hosted provider smoke test are tracked separately.
