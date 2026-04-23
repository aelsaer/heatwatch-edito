{{- define "heatwatch-service.name" -}}
heatwatch-service
{{- end -}}

{{- define "heatwatch-service.fullname" -}}
{{ include "heatwatch-service.name" . }}
{{- end -}}
