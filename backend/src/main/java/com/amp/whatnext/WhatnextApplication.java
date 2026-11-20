package com.amp.whatnext;

import org.springframework.boot.SpringApplication;
import org.springframework.boot.autoconfigure.SpringBootApplication;
import org.springframework.boot.context.properties.ConfigurationPropertiesScan;

@SpringBootApplication
@ConfigurationPropertiesScan
public class WhatnextApplication {

	public static void main(String[] args) {
		SpringApplication.run(WhatnextApplication.class, args);
	}

}
