"""Banco de frases criollas ecuatorianas y generador aleatorio para Garabato Criollo."""

from __future__ import annotations

import random
from typing import Iterable, Optional

CREOLE_PROMPTS: list[str] = [
    # Comida y bebida típica
    "Un encebollado con harto chifle y limón para curar el chuchaqui",
    "Un bolón de verde mixto peleando contra un tigrillo",
    "Poniéndole demasiado ají de tomate de árbol a la salchipapa",
    "Un chancho hornado con mote mirando el partido de la Tri",
    "Un cuy asado escapando por la Panamericana",
    "Comiendo guatita en la hueca del barrio a las siete de la mañana",
    "Un llapingacho con huevo frito haciendo pesas en el gimnasio",
    "Pidiendo yapa de fritada en el mercado central",
    "Un morocho calientito con empanada de viento gigante",
    "Tomando biela bien helada en la esquina con los panas",
    "Un ceviche de concha con canguil y patacones voladores",
    "Un helado de paila derritiéndose bajo el sol de Guayaquil",
    "Un pan de yuca con yogur de mora en el recreo",
    "Haciendo vaca entre cinco panas para comprar una jabita",
    # Transporte y ciudad
    "Colgado de la puerta del bus con reguetón a todo volumen",
    "El trole frenando de golpe y todos volando como fichas de dominó",
    "Un taxi amarillo negociando la carrera por la ventana",
    "Lluvia torrencial en Quito mientras brilla un solazo en el otro lado",
    "El perro callejero que se sube a dormir en la Metrovía",
    "Esperando la buseta bajo un aguacero sin paraguas",
    "Un mototaxi tuneado con luces neón y alerón de avión",
    "Subiendo las gradas de Las Peñas después de almorzar seco de pollo",
    "Un vendedor de agua de coco haciendo malabares en el semáforo",
    "Quedarse dormido en el bus y despertarse en el terminal terrestre",
    # Jerga y situaciones cotidianas
    "Pana chiro contando monedas de a centavo para el pasaje",
    "Dando papaya con el celular nuevo en plena parada del bus",
    "Llegando tarde a la reunión pero diciendo que ya estás a la vuelta",
    "La vecina chismosa mirando tras la cortina con binoculares",
    "Un chuchaqui nivel dios hablando con el ventilador",
    "Ponerse las pilas a medianoche antes del examen final",
    "El pana que dice acolita y termina haciendo todo él solo",
    "Quedar como la guayabera en medio de la fiesta de graduación",
    "Un ñeque cósmico levantando un cilindro de gas amarillo",
    "Alguien diciendo simón mientras mueve la cabeza diciendo no",
    "El tío contando el mismo chiste en Navidad por décimo año",
    "Una mamá ecuatoriana buscando algo con la chancla en la mano",
    "Haciendo fila en el banco con cara de lunes por la mañana",
    "El vecino poniendo música a todo dar un domingo a las seis",
    "Un pana diciendo ya voy saliendo mientras sigue en pijama",
    "Tratando de abrir una funda de leche con los dientes",
    "Regateando diez centavos en la feria del sábado",
    "El que siempre pide solo una probadita y se come la mitad",
    "Un amigo diciendo de ley nos vemos el finde y desaparece",
    "Poniendo cara de ele cuando te cuentan un chisme buenísimo",
    # Naturaleza, cultura y personajes
    "Una iguana de Galápagos tomando el sol con gafas oscuras",
    "Un cóndor andino tomándose una selfie sobre el Cotopaxi",
    "Un diablo huma bailando breakdance en la plaza grande",
    "Una llama con bufanda tejiendo un poncho en Otavalo",
    "Un piquero de patas azules estrenando zapatos de charol",
    "El Chulla Quiteño pidiendo fiado en la tienda de la esquina",
    "Un cangrejo rojo de manglar escapando de la olla",
    "Un papagayo gritando qué bestia en medio de la selva",
    "Jugando ecuavoley bajo la lluvia con apuestas de cola",
    "Un cuarenta intenso donde alguien grita dos por diez",
    "Quemando un año viejo gigante relleno de aserrín",
    "Las viudas pidiendo caridad en el semáforo con peluca",
    "Jugando carnaval con carioca y baldes desde la terraza",
    "Un turista perdido preguntando dónde queda la Mitad del Mundo",
    "Un mono machín robándose las bananas del campamento",
    "Un partido de fútbol en cancha de tierra con arcos de piedras",
    "El arquero volando para tapar un penal en el campeonato barrial",
    "Un cantante de pasillo llorando con guitarra bajo un farol",
    "Un DJ de chiva quiteña poniendo cumbia en plena avenida",
    "Un policía de tránsito bailando mientras dirige el tráfico",
    "Un gato durmiendo encima del tanque de agua en la terraza",
    "Un gallo cantando a las cuatro de la mañana en plena ciudad",
    "Alguien intentando dormir con un zancudo en el oído en la costa",
    "Un niño persiguiendo al carro de los helados en chancletas",
]

PLAYER_AVATARS: list[str] = [
    "🦙",
    "🦜",
    "🦀",
    "🦎",
    "🦅",
    "🌋",
    "🍌",
    "🥥",
    "🍲",
    "🚌",
    "🎭",
    "⚽",
    "🎸",
    "🌶️",
    "🐢",
    "🦊",
]


def get_random_prompt(exclude: Optional[Iterable[str]] = None) -> str:
    """Devuelve una frase criolla aleatoria evitando repeticiones recientes."""
    excluded = set(exclude or ())
    candidates = [p for p in CREOLE_PROMPTS if p not in excluded]
    if not candidates:
        candidates = CREOLE_PROMPTS
    return random.choice(candidates)


def get_prompt_suggestions(
    count: int = 3, exclude: Optional[Iterable[str]] = None
) -> list[str]:
    """Devuelve hasta `count` sugerencias distintas de frases criollas."""
    excluded = set(exclude or ())
    candidates = [p for p in CREOLE_PROMPTS if p not in excluded]
    if len(candidates) < count:
        candidates = list(CREOLE_PROMPTS)
    return random.sample(candidates, k=min(count, len(candidates)))
