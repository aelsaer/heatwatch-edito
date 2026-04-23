{{- define "heatwatch-process.name" -}}
heatwatch-process
{{- end -}}

{{- define "heatwatch-process.fullname" -}}
{{ include "heatwatch-process.name" . }}
{{- end -}}
