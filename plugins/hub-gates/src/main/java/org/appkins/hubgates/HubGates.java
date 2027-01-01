package org.appkins.hubgates;

import com.google.gson.Gson;
import com.google.inject.Inject;
import java.io.ByteArrayOutputStream;
import java.io.DataOutputStream;
import java.io.IOException;
import java.io.Reader;
import java.io.UncheckedIOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import java.util.stream.Stream;
import net.kyori.adventure.text.Component;
import net.kyori.adventure.text.format.NamedTextColor;
import net.kyori.adventure.title.Title;
import org.apache.logging.log4j.Level;
import org.apache.logging.log4j.LogManager;
import org.apache.logging.log4j.Logger;
import org.spongepowered.api.ResourceKey;
import org.spongepowered.api.Server;
import org.spongepowered.api.Sponge;
import org.spongepowered.api.command.exception.CommandException;
import org.spongepowered.api.data.Keys;
import org.spongepowered.api.entity.living.player.gamemode.GameMode;
import org.spongepowered.api.entity.living.player.gamemode.GameModes;
import org.spongepowered.api.entity.living.player.server.ServerPlayer;
import org.spongepowered.api.event.Listener;
import org.spongepowered.api.event.lifecycle.RegisterChannelEvent;
import org.spongepowered.api.event.lifecycle.StartedEngineEvent;
import org.spongepowered.api.event.network.ServerSideConnectionEvent;
import org.spongepowered.api.network.channel.raw.RawDataChannel;
import org.spongepowered.api.scheduler.Task;
import org.spongepowered.api.util.Ticks;
import org.spongepowered.api.world.server.ServerWorld;
import org.spongepowered.math.vector.Vector3d;
import org.spongepowered.plugin.PluginContainer;
import org.spongepowered.plugin.builtin.jvm.Plugin;

/**
 * Turns the edge of the hub city into the way out.
 *
 * <p>The city is divided into one sector per gate. A player who passes the city limits, or falls
 * off the island, goes to the shard of the gate in that sector. HUB_TARGETS lists the shards by
 * their Velocity name; the shape of the city comes from hub-city.json in the world folder, which
 * hub-city.py writes. Without both, the plugin does nothing.
 */
@Plugin("hubgates")
public final class HubGates {

  private static final ResourceKey OVERWORLD = ResourceKey.minecraft("overworld");

  /** How long a player waits at the gate before the next attempt, if a shard does not answer. */
  private static final long RETRY_NANOS = 5_000_000_000L;

  private static final List<String> SETUP =
      List.of(
          "gamerule doMobSpawning false",
          "gamerule doPatrolSpawning false",
          "gamerule doTraderSpawning false",
          "gamerule doInsomnia false",
          "gamerule doFireTick false",
          "gamerule doWeatherCycle false",
          "gamerule mobGriefing false",
          "gamerule randomTickSpeed 0",
          "gamerule fallDamage false",
          "gamerule keepInventory true",
          "gamerule announceAdvancements false",
          "gamerule spawnRadius 0");

  /** Contents of hub-city.json. */
  private record City(int gates, double limit, double fallY, double warn, double[] spawn) {}

  private final PluginContainer plugin;
  private final Logger logger;
  private final Map<UUID, Long> sent = new HashMap<>();
  private RawDataChannel proxy;
  private City city;
  private List<String> targets = List.of();

  @Inject
  HubGates(PluginContainer plugin, Logger logger) {
    this.plugin = plugin;
    this.logger = logger;
  }

  @Listener
  public void onRegisterChannel(RegisterChannelEvent event) {
    proxy = event.register(ResourceKey.of("bungeecord", "main"), RawDataChannel.class);
  }

  @Listener
  public void onStarted(StartedEngineEvent<Server> event) {
    String list = System.getenv().getOrDefault("HUB_TARGETS", "");
    targets = Stream.of(list.split(",")).map(String::strip).filter(s -> !s.isEmpty()).toList();
    Path file = world().directory().resolve("hub-city.json");
    if (targets.isEmpty() || !Files.exists(file)) {
      logger.warn("Not a hub: HUB_TARGETS is '{}', {} exists: {}", list, file, Files.exists(file));
      return;
    }
    try (Reader reader = Files.newBufferedReader(file)) {
      city = new Gson().fromJson(reader, City.class);
    } catch (IOException e) {
      throw new UncheckedIOException(e);
    }
    if (targets.size() > city.gates) {
      logger.warn(
          "The city has {} gates for {} shards; no gate leads to {}",
          city.gates, targets.size(), targets.subList(city.gates, targets.size()));
    }

    quietSponge();
    SETUP.forEach(this::run);
    Vector3d spawn = spawn();
    run("setworldspawn %d %d %d".formatted(spawn.floorX(), spawn.floorY(), spawn.floorZ()));
    Sponge.server()
        .scheduler()
        .submit(Task.builder().plugin(plugin).interval(Ticks.of(5)).execute(this::patrol).build());
    logger.info("{} gates lead to {}", city.gates, targets);
  }

  /**
   * Sponge describes every block entity and entity it ticks in a trace message. NeoForge's logging
   * setup lets those through to the last filter, so the text is built and thrown away each tick.
   * The city has thousands of block entities: this took 40% of the server thread.
   */
  private void quietSponge() {
    try {
      Class.forName("org.apache.logging.log4j.core.config.Configurator")
          .getMethod("setLevel", String.class, Level.class)
          .invoke(null, "sponge", Level.INFO);
      logger.info("Sponge trace logging on: {}", LogManager.getLogger("sponge").isTraceEnabled());
    } catch (ReflectiveOperationException e) {
      logger.warn("Could not turn off Sponge's trace logging", e);
    }
  }

  /** Everyone arrives in the centre, also players who were at the edge when they left. */
  @Listener
  public void onJoin(ServerSideConnectionEvent.Join event) {
    if (city == null) {
      return;
    }
    ServerPlayer player = event.player();
    player.setLocation(world().location(spawn()));
    player.setRotation(new Vector3d(0, 180, 0));
    player.showTitle(
        Title.title(
            Component.text("Aeronautics MMO", NamedTextColor.GOLD),
            Component.text("Leave through a gate to enter the overworld")));
  }

  @Listener
  public void onLeave(ServerSideConnectionEvent.Leave event) {
    sent.remove(event.profile().uniqueId());
  }

  private void patrol() {
    for (ServerPlayer player : List.copyOf(Sponge.server().onlinePlayers())) {
      GameMode mode = player.get(Keys.GAME_MODE).orElseThrow();
      // Builders in creative or spectator mode may work outside the walls
      if (mode.equals(GameModes.CREATIVE.get()) || mode.equals(GameModes.SPECTATOR.get())) {
        continue;
      }
      Vector3d at = player.position();
      double radius = Math.hypot(at.x(), at.z());
      boolean outside =
          radius > city.limit || at.y() < city.fallY || !player.world().key().equals(OVERWORLD);
      if (!outside && radius < city.warn) {
        continue;
      }
      double turn = Math.atan2(at.x(), -at.z()) / (2 * Math.PI);
      int gate = Math.floorMod(Math.round(turn * city.gates), city.gates);
      String target = targets.get(gate % targets.size());
      if (outside) {
        leave(player, gate, target);
      } else {
        player.sendActionBar(
            Component.text("Gate " + (gate + 1) + " to " + target, NamedTextColor.GOLD));
      }
    }
  }

  private void leave(ServerPlayer player, int gate, String target) {
    // Back inside first: if the shard is down, the player is left standing at the gate
    double angle = 2 * Math.PI * gate / city.gates;
    double radius = city.warn - 20;
    player.setLocation(
        world()
            .location(
                Math.floor(Math.sin(angle) * radius) + 0.5,
                city.spawn[1],
                Math.floor(-Math.cos(angle) * radius) + 0.5));
    player.offer(Keys.VELOCITY, Vector3d.ZERO);

    long now = System.nanoTime();
    Long last = sent.get(player.uniqueId());
    if (last != null && now - last < RETRY_NANOS) {
      return;
    }
    sent.put(player.uniqueId(), now);
    logger.info("{} leaves through gate {} to {}", player.name(), gate + 1, target);
    player.sendActionBar(Component.text("Travelling to " + target, NamedTextColor.GOLD));

    ByteArrayOutputStream message = new ByteArrayOutputStream();
    try (DataOutputStream out = new DataOutputStream(message)) {
      out.writeUTF("Connect");
      out.writeUTF(target);
    } catch (IOException e) {
      throw new UncheckedIOException(e);
    }
    proxy
        .play()
        .sendTo(player, buf -> buf.writeBytes(message.toByteArray()))
        .exceptionally(
            e -> {
              logger.error("Could not ask the proxy to move {}", player.name(), e);
              return null;
            });
  }

  private ServerWorld world() {
    return Sponge.server().worldManager().world(OVERWORLD).orElseThrow();
  }

  private Vector3d spawn() {
    return new Vector3d(city.spawn[0], city.spawn[1], city.spawn[2]);
  }

  private void run(String command) {
    try {
      Sponge.server().commandManager().process(Sponge.systemSubject(), command);
    } catch (CommandException e) {
      logger.error("'{}' failed", command, e);
    }
  }
}
