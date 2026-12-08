# Publishing YUKI'S OPTIMIZER to GitHub

## Create your repository

1. Sign in to your GitHub account and create an empty repository named `YukisOptimizer`.
2. Keep README, license, and .gitignore initialization unchecked: the local project already contains README and .gitignore files. Choose a license separately if you want to grant reuse rights.
3. Open a terminal in this project directory.

## Commit with your own GitHub identity

Replace the placeholders below. Use the exact private noreply address shown in GitHub **Settings → Emails**, or an email verified on your account.

```sh
git init -b main
git config --local user.name "YOUR_GITHUB_USERNAME"
git config --local user.email "YOUR_GITHUB_NOREPLY_EMAIL"
git add .
git commit -m "Initial release of YUKI'S OPTIMIZER"
git remote add origin https://github.com/YOUR_GITHUB_USERNAME/YukisOptimizer.git
git push -u origin main
```

Authenticate through GitHub's normal sign-in flow. Keep passwords and access tokens out of source files and commit messages.

The project is supplied without Git history, author trailers, or an AI contributor entry. GitHub's Contributors view is calculated from commit history and associated email addresses, not from a README list. The commands above attribute your initial commit to the identity you configure. Future contributions and merged commits can change that list.

## Download built applications

After pushing, open **Actions → Tests and builds → the completed run → Artifacts**. Download the Windows or Linux artifact and extract it. The Windows artifact contains `YukisOptimizer.exe`; the Linux artifact contains `YukisOptimizer`.

These are workflow artifacts, not automatically published GitHub Releases. To publish a release, create a version tag/release in GitHub and attach the extracted executables. Review and test each platform's build first.

## Before uploading

- Run `python3 -m unittest -v` on Linux or `py -3 -m unittest -v` on Windows.
- Review the files with `git diff --cached` before your first commit.
- Keep local logs, virtual environments, generated binaries, secrets, and personal data out of the repository; `.gitignore` covers common generated files.
- Choose your own license before advertising the project as open source. A public repository alone does not grant general reuse rights.
