# Negocios para la demo

Cada `.json` de esta carpeta es un negocio. `huellitas.json` es ficticio: "Hospital Veterinario Huellitas", con dirección,
teléfonos y precios inventados.

Para un negocio nuevo, copia el `.json`, cambia los datos y corre desde la raíz del proyecto:

```
backend/.venv/Scripts/python demos/cargar_demo.py demos/<archivo>.json
```

El cargador cambia los datos del negocio demo. Los servicios y preguntas que no vienen en el archivo se **desactivan**
(no se borran). No toca citas, pláticas ni el WhatsApp.
