# Imprimir pelo celular, com o PC desligado

Uma sessão do Claude na nuvem fatia e põe o pedido na fila; o Raspberry busca, manda a foto da mesa e só imprime
depois da confirmação da pessoa.

```
nuvem (fatiar.py) -> fila.py enviar -> API /jobs + S3 privado -> print_queue.py no Raspberry
   -> luz acesa, foto da mesa -> pessoa confirma -> tomada ligada (HA) -> OctoPrint imprime
   -> sincronizar_pasta.py baixa modelo e gcode para Documents\3D quando o PC liga
```

## Regras do Vitor

- **Nada imprime sem o ok dele**, dado depois de ver a foto da mesa e de pôr o filamento. O pedido original não vale como ok.
- **O filamento costuma ficar fora da impressora**, e não há sensor. Todo pedido de ok diz o material, a cor e as gramas,
  e pergunta se o filamento está no lugar e se a mesa está vazia.
- **Das 18h às 6h, luz acesa em toda foto**, antes e durante a impressão. O Raspberry acende e recusa foto da mesa escura; se
  ainda assim sair escura, peça a ele para acender a luz antes de seguir. Escreva isso também no pedido de ok.
- Colocar o filamento e tirar a peça são os únicos passos manuais. O notebook fica desligado: nada pode depender dele.
- Responda em português.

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
4. Em até ~1 min: `fila.py foto <id> mesa.jpg`. A luz acende e apaga sozinha. **Mostre a foto** com material, cor, gramas e
   tempo, e ofereça: imprimir (filamento já no lugar e mesa vazia), aquecer para carregar o filamento, ou cancelar.
   Se houver algo na mesa ou a foto estiver escura demais, diga. Se a mesa não couber inteira na foto, peça outra com
   `fila.py nova-foto <id> --mesa <Y>` (liga a impressora e move só a mesa, nunca com ele mexendo nela).
5. Se ele pedir para carregar: `fila.py aquecer <id>`. Liga a impressora e aquece o bico. Quando `ver` mostrar `heated`
   (uns 3 a 5 min), avise que ele tem 15 min e que o bico está quente. Sem confirmação, o bico desliga sozinho e o pedido
   volta para uma foto nova.
6. Só com o ok dele para **essa** foto: `fila.py confirmar <id> <bedKey>`. A foto vale 30 min e o ok, 10 min. Se passar,
   `fila.py nova-foto <id>` e pergunte de novo.
7. `fila.py ver <id>`: `started` = começou; `failed` traz o motivo em `error`.

Para acompanhar: `fila.py ao-vivo <printId> foto.jpg` (foto nova a cada minuto, mais ou menos; avisa se saiu escura).

Durante a impressão, o Home Assistant manda o andamento para o iPhone dele e, no fim, desliga a tomada depois de esfriar.

Modelos já impressos estão no site: `GET https://api.3d.vsoller.com.br/prints` traz `stlKey`, servido em
`https://3d.vsoller.com.br/<stlKey>`.

Chave: na nuvem, segredo de rede do host `api.3d.vsoller.com.br`, cabeçalho `x-api-key`. Nunca no repositório (é público).

Testes: `python backend/tests/test_jobs.py`, `python backend/tests/test_filaments.py` e `python scripts/test_fila.py` (não tocam na AWS nem na impressora).
