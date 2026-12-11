#pragma once
// Ajustes de la pantalla. Si cambias algo aquí, GitHub vuelve a compilar el programa
// y basta con instalarlo otra vez desde la página de instalación.

// Dónde publica GitHub las imágenes (con la barra final)
#define URL_BASE "https://antoniomiguelmart.github.io/pantalla-epaper/"

// Hora de España (cambia sola entre verano e invierno)
#define ZONA_HORARIA "CET-1CEST,M3.5.0,M10.5.0/3"

// Cuándo se despierta: cada hora, en el minuto MINUTO, de HORA_PRIMERA a HORA_ULTIMA.
// GitHub genera las imágenes a las y 5 y a las y 35, así que a las y 10 ya están.
#define HORA_PRIMERA 7
#define HORA_ULTIMA 23
#define MINUTO 10
// Un despertar más por la tarde para ver cuanto antes los precios de mañana (salen hacia las 20:15)
#define EXTRA_HORA 20
#define EXTRA_MINUTO 45

// Lo que pone encima de la temperatura
#define NOMBRE_ESTANCIA "PASILLO"

// Red WiFi que crea la pantalla para configurarla desde el móvil
#define RED_CONFIG "Pantalla-frigo"
#define MINUTOS_CONFIG 5            // tiempo para configurarla antes de rendirse
#define SEGUNDOS_PULSACION_CONFIG 5 // mantener pulsado el botón verde para volver a configurar el WiFi

// Una vez al día (en la primera actualización) se limpia la tinta en blanco y negro antes de
// pintar en grises, para que no queden restos de imágenes anteriores. 0 = nunca.
#define LIMPIEZA_DIARIA 1
