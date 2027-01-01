// Needs JDK 21 or later. `gradle deploy` updates the jar that the Helm chart ships.
plugins { java }

version = "1.0.0"

repositories {
    maven("https://repo.spongepowered.org/repository/maven-public/")
    mavenCentral()
}

dependencies { compileOnly("org.spongepowered:spongeapi:17.0.0") }

tasks.withType<JavaCompile> { options.release = 21 }

tasks.processResources {
    inputs.property("version", version)
    filesMatching("META-INF/sponge_plugins.json") { expand("version" to version) }
}

// Same bytes on every build, so the committed jar only changes with the source
tasks.withType<AbstractArchiveTask> {
    isPreserveFileTimestamps = false
    isReproducibleFileOrder = true
}

tasks.register<Copy>("deploy") {
    from(tasks.jar)
    into("../../charts/mc-mmo/files")
    rename { "hub-gates.jar" }
}
