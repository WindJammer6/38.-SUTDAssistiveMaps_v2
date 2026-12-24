// Keys come from the settings of whoever runs this, never from a file in git.
using './main.bicep'

param stage = 'live'
param image = readEnvironmentVariable('SAM_IMAGE')
param registryUser = readEnvironmentVariable('REGISTRY_USER')
param registryToken = readEnvironmentVariable('REGISTRY_TOKEN')
param telegramToken = readEnvironmentVariable('TELEGRAM_BOT_TOKEN')
param webhookSecret = readEnvironmentVariable('WEBHOOK_SECRET')
param ltaKey = readEnvironmentVariable('LTA_ACCOUNT_KEY')
param googleKey = readEnvironmentVariable('GOOGLE_API_KEY')
param langsmithKey = readEnvironmentVariable('LANGSMITH_API_KEY')
