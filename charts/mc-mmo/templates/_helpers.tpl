{{- define "mc-mmo.fullname" -}}
{{- printf "%s" .Release.Name | trunc 48 | trimSuffix "-" -}}
{{- end -}}

{{- define "mc-mmo.forwardingSecretName" -}}
{{- if .Values.global.forwardingSecret.existingSecret -}}
{{- .Values.global.forwardingSecret.existingSecret -}}
{{- else -}}
{{- printf "%s-velocity-forwarding" (include "mc-mmo.fullname" .) -}}
{{- end -}}
{{- end -}}
