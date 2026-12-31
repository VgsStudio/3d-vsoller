# Imprimir pelo celular, com o PC desligado

Uma sessão do Claude na nuvem fatia e põe o pedido na fila; o Raspberry busca, manda a foto da mesa e só imprime
depois da confirmação da pessoa.

```
nuvem (fatiar.py) -> fila.py enviar -> API /jobs + S3 privado -> print_queue.py no Raspberry
   -> luz acesa, foto da mesa -> pessoa assina o ok no celular, o Raspberry confere -> tomada ligada (HA) -> OctoPrint imprime
   -> sincronizar_pasta.py baixa modelo e gcode para Documents\3D quando o PC liga
```

## Regras do Vitor

- **Nada imprime sem o ok dele**, dado depois de ver a foto da mesa e de pôr o filamento. O pedido original não vale como ok.
- **O filamento costuma ficar fora da impressora**, e não há sensor. Todo pedido de ok diz o material, a cor e as gramas,
  e pergunta se o filamento está no lugar e se a mesa está vazia.
- **Das 18h às 6h, luz acesa em toda foto**, antes e durante a impressão. Ela acende só para a foto, nunca o tempo
  todo. O Raspberry acende e recusa foto da mesa escura; se
  ainda assim sair escura, peça a ele para acender a luz antes de seguir. Escreva isso também no pedido de ok.
- Colocar o filamento e tirar a peça são os únicos passos manuais. O notebook fica desligado: nada pode depender dele.
- Responda em português.

## O que o código garante

A chave da API é a mesma que o Claude usa, então ela não aprova nada. O ok é uma assinatura feita com o Face ID do Vitor na
página `/ok`, e quem confere é o Raspberry (`scripts/approval.py`), que só guarda a chave pública.

| Regra | Quem garante |
|---|---|
| Imprimir, aquecer e mover a mesa só com o ok dele | Raspberry: sem assinatura válida, o pedido falha |
| O ok vale para aquela foto, aquele arquivo e uma vez só; o de aquecer não imprime | Raspberry |
| Ok para imprimir depois de carregar o filamento | Raspberry pede outra assinatura com o bico quente |
| Foto da mesa clara, e luz acesa ao começar, a qualquer hora | Raspberry recusa |
| Das 18h às 6h, durante a impressão, luz só para a foto, a cada 5 min | `pi_agent.py` acende; se a lâmpada falhar, a foto sai escura e `ao-vivo` avisa |
| Bico levantado e no meio da mesa antes de aquecer para o filamento | Raspberry, sempre nessa ordem |
| Arquivo que sai da mesa, sem `G29` ou quente demais | Raspberry recusa, além do `fatiar.py` |
| Mesa inteira e vazia, filamento certo, ninguém mexendo | **só o Vitor**, que marca isso antes de assinar: não há sensor |

Fora do alcance destas travas: quem entra no Raspberry por SSH, usa a tela do OctoPrint ou a própria impressora.

Cadastrar um celular: abrir `https://3d.vsoller.com.br/ok`, criar a chave, pôr a linha em `~/.vsoller3d_approvers` no Raspberry
e conferir se o código que `python3 ~/vsoller3d/approval.py` mostra é o mesmo da tela.

## Filamentos

`nuvem/filamentos.py` lista, cadastra e corrige o estoque (o mesmo de `GET /filaments`). O gasto de cada impressão, inclusive
a que falha no meio, é descontado sozinho. Quando ele disser que comprou, pesou ou acabou um rolo, registre na hora
(`cadastrar`, `pesar`, `acabou`). Peso na balança inclui o carretel: use `--carretel`. Não invente quantidade: sem informação,
deixe em branco; se for conta sua, use `--estimativa`. Em rolo estimado, a API desconta 10% a mais do gasto, pelas perdas. Para sugerir as cores de um projeto, parta do que está no estoque.

## Passo a passo (para o Claude)

1. `bash nuvem/setup.sh` (uma vez por sessão, ~310 MB).
2. `python3 nuvem/fatiar.py peca.stl --material PLA -o Nome_PLA.gcode`. O nome do gcode leva o material (o site lê dali).
   Receitas por tipo de peça em `CLAUDE.md`. Só há perfil para PLA e PETG: não invente temperatura. Escolha material e cor entre os que ele tem
   (`python3 nuvem/filamentos.py listar`). Não sabe qual usar? Pergunte.
3. `python3 nuvem/fila.py enviar Nome_PLA.gcode peca.stl --titulo "..." --filamento fil-pla-branco --pasta GADGETS/Nome`.
   Ele diz quanto a peça gasta e quanto resta no rolo; se avisar que pode não chegar, conte ao Vitor antes do ok.
4. Em até ~1 min: `fila.py foto <id> mesa.jpg`. **Mostre a foto** com material, cor, gramas e tempo, e mande o link que o
   comando mostra. É nele que o Vitor manda imprimir, aquecer para carregar o filamento, ou mover a mesa se ela não couber
   inteira na foto. Se houver algo na mesa ou a foto estiver escura demais, diga.
5. Se ele aquecer, `ver` mostra `heated` em uns 3 a 5 min: avise que ele tem 15 min e que o bico está quente. O ok para
   imprimir é outro, no mesmo link, depois do filamento. Sem ele, o bico desliga sozinho e o pedido volta para uma foto nova.
6. A foto vale 30 min e o ok, 10 min. Se passar, `fila.py nova-foto <id>` e mande o link de novo.
7. `fila.py ver <id>`: `started` = começou; `failed` traz o motivo em `error`.

Para acender a luz a qualquer hora, também durante a impressão, com uma foto junto: `fila.py luz`. O Home Assistant apaga
depois de 60 s, ou deixa como está se ela já estava acesa. É a única coisa que o Claude liga sozinho.

Para acompanhar: `fila.py ao-vivo <printId> foto.jpg` (foto nova a cada minuto, ou a cada 5 das 18h às 6h; avisa se saiu escura).

Durante a impressão, o Home Assistant manda o andamento para o iPhone dele e, no fim, desliga a tomada depois de esfriar.

Modelos já impressos estão no site: `GET https://api.3d.vsoller.com.br/prints` traz `stlKey`, servido em
`https://3d.vsoller.com.br/<stlKey>`.

Chave: na nuvem, segredo de rede do host `api.3d.vsoller.com.br`, cabeçalho `x-api-key`. Nunca no repositório (é público).

Uma chave por papel (`backend/app/auth.py`), para trocar uma sem mexer nas outras. Todas vão no mesmo cabeçalho:

| Chave | Onde fica | O que faz |
|---|---|---|
| `ADMIN_API_KEY` | `infra/.env` do notebook e segredo do GitHub | tudo; é a do Vitor |
| `PI_API_KEY` | `~/.vsoller3d_agent.env` do Raspberry, como `VSOLLER_3D_API_KEY` | foto da mesa, andamento da impressão, registros do site |
| `CLAUDE_API_KEY` | segredo de rede do ambiente da nuvem | pedir impressão, cancelar, luz, filamentos, registros do site |
| `ACTIONS_API_KEY` | segredo do GitHub | só registros do site (conjuntos) |

Nenhuma delas dá o ok. As três últimas só existem se estiverem nos segredos do GitHub: o deploy as leva para a API.

Testes: `python backend/tests/test_jobs.py`, `python backend/tests/test_filaments.py` e `python scripts/test_fila.py` (não tocam na AWS nem na impressora).
